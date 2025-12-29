"""
Новый модуль аутентификации на основе auth_script.py.
Заменяет simplified_real_kerberos_auth.py
"""
import os
import logging
from typing import Dict, Any, Optional
from datetime import datetime
from flask import request, g, current_app

from auth.auth_script import get_username_from_kerberos
from auth.ad_user_info import get_user_info_by_login


class NewAuth:
    """Новый класс аутентификации с использованием auth_script.py"""
    
    def __init__(self, app=None):
        self.app = app
        self.logger = logging.getLogger(__name__)
        
        if app is not None:
            self.init_app(app)
    
    def init_app(self, app):
        """Инициализация аутентификации"""
        self.app = app
        self.realm = app.config.get('KERBEROS_REALM', 'EXAMPLE.COM')
        
        # Регистрация обработчиков
        app.before_request(self._authenticate_user)
        
        self.logger.info("New Authentication initialized")
    
    def _authenticate_user(self):
        """Аутентификация пользователя через новый механизм"""
        try:
            # Получаем логин из Kerberos или Windows Auth
            auth_header = request.headers.get('Authorization')
            username = get_username_from_kerberos(auth_header=auth_header)
            
            if not username:
                # Если не удалось получить логин, создаем guest пользователя
                g.user_info = {
                    'username': 'guest',
                    'full_name': 'Guest User',
                    'role': 'user',
                    'auth_method': 'none',
                    'ip_address': request.remote_addr
                }
                return
            
            # Получаем данные из AD
            ad_info = get_user_info_by_login(username)
            
            # Автоматическая регистрация/обновление пользователя в БД
            self._auto_register_user(username, ad_info)
            
            # Определяем роль
            role = self._determine_user_role(username)
            
            # Формируем полное имя
            full_name_parts = [
                ad_info.get('sur_name', ''),
                ad_info.get('first_name', ''),
                ad_info.get('second_name', '')
            ]
            full_name = ' '.join(part for part in full_name_parts if part).strip() or username
            
            # Формируем user_info
            g.user_info = {
                'username': username.lower(),
                'full_name': full_name,
                'surname': ad_info.get('sur_name', ''),
                'fst_name': ad_info.get('first_name', ''),
                'sec_name': ad_info.get('second_name', ''),
                'department': ad_info.get('department', '') or os.environ.get('DEFAULT_USER_DEPARTMENT', ''),
                'position': ad_info.get('position', '') or os.environ.get('DEFAULT_USER_POSITION', ''),
                'email': f"{username.lower()}@company.com",
                'role': role,
                'auth_method': 'kerberos' if auth_header and auth_header.startswith('Negotiate ') else 'windows_fallback',
                'ip_address': request.remote_addr,
                'domain': os.environ.get('USERDOMAIN', 'LOCAL'),
                'principal': f"{username.lower()}@{self.realm}"
            }
            
            self.logger.info(f"User authenticated: {username} ({role})")
            
        except Exception as e:
            self.logger.error(f"Authentication error: {e}")
            g.user_info = {
                'username': 'guest',
                'full_name': 'Guest User',
                'role': 'user',
                'auth_method': 'none',
                'ip_address': request.remote_addr
            }
    
    def _determine_user_role(self, username: str) -> str:
        """Определение роли пользователя из БД"""
        try:
            from database.models import db_manager, User
            
            session = db_manager.get_session()
            try:
                user = session.query(User).filter(
                    User.username == username.lower()
                ).first()
                
                if user:
                    return user.role
                
                # Если пользователь не найден в БД, используем хардкод
                admin_users = [
                    'admin', 'administrator', 'root', 'manager',
                    'админ', 'администратор', 'руководитель',
                    'system', 'service'
                ]
                
                if username.lower() in admin_users:
                    return 'admin'
                
                return 'user'
                
            finally:
                session.close()
                
        except Exception as e:
            self.logger.error(f"Ошибка определения роли для {username}: {e}")
            return 'user'
    
    def _auto_register_user(self, username: str, ad_info: Dict[str, str]):
        """Автоматическая регистрация пользователя в БД с данными из AD"""
        try:
            from database.models import db_manager, User
            
            session = db_manager.get_session()
            try:
                # Проверяем, существует ли пользователь
                existing_user = session.query(User).filter(
                    User.username == username.lower()
                ).first()
                
                # Формируем данные
                full_name_parts = [
                    ad_info.get('sur_name', ''),
                    ad_info.get('first_name', ''),
                    ad_info.get('second_name', '')
                ]
                full_name = ' '.join(part for part in full_name_parts if part).strip() or username
                
                department = ad_info.get('department', '') or os.environ.get('DEFAULT_USER_DEPARTMENT', '')
                position = ad_info.get('position', '') or os.environ.get('DEFAULT_USER_POSITION', '')
                
                # Определяем роль
                role = self._determine_user_role(username)
                
                if existing_user:
                    # Обновляем существующего пользователя
                    updated = False
                    if ad_info.get('sur_name') and not existing_user.surname:
                        existing_user.surname = ad_info.get('sur_name')
                        updated = True
                    if ad_info.get('first_name') and not existing_user.fst_name:
                        existing_user.fst_name = ad_info.get('first_name')
                        updated = True
                    if ad_info.get('second_name') and not existing_user.sec_name:
                        existing_user.sec_name = ad_info.get('second_name')
                        updated = True
                    if department and existing_user.department != department:
                        existing_user.department = department
                        updated = True
                    if ad_info.get('position') and not existing_user.position:
                        existing_user.position = ad_info.get('position')
                        updated = True
                    if not existing_user.principal:
                        existing_user.principal = f"{username.lower()}@{self.realm}"
                        existing_user.realm = self.realm
                        updated = True
                    existing_user.last_login = datetime.now()
                    existing_user.role = role
                    
                    if updated:
                        session.commit()
                        self.logger.info(f"🔄 Пользователь {username} обновлен из AD")
                else:
                    # Создаем нового пользователя
                    new_user = User(
                        username=username.lower(),
                        full_name=full_name,
                        surname=ad_info.get('sur_name', ''),
                        fst_name=ad_info.get('first_name', ''),
                        sec_name=ad_info.get('second_name', ''),
                        department=department,
                        position=position,
                        email=f"{username.lower()}@company.com",
                        principal=f"{username.lower()}@{self.realm}",
                        realm=self.realm,
                        role=role,
                        is_active=True,
                        last_login=datetime.now()
                    )
                    session.add(new_user)
                    session.commit()
                    self.logger.info(f"✅ Новый пользователь зарегистрирован: {username}")
                
            except Exception as e:
                session.rollback()
                self.logger.error(f"❌ Ошибка при регистрации пользователя {username}: {e}")
                raise
            finally:
                session.close()
                
        except Exception as e:
            self.logger.error(f"❌ Критическая ошибка при регистрации пользователя {username}: {e}")


def init_new_auth(app):
    """Инициализация нового механизма аутентификации"""
    auth = NewAuth(app)
    return auth


