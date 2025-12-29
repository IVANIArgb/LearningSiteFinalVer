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
            ad_info_raw = get_user_info_by_login(username)
            
            # Очищаем и валидируем данные
            ad_info = self._validate_and_clean_ad_info(ad_info_raw)
            
            # Автоматическая регистрация/обновление пользователя в БД
            self._auto_register_user(username, ad_info)
            
            # Определяем роль
            role = self._determine_user_role(username)
            
            # Получаем очищенные данные из БД для g.user_info (приоритет БД)
            from database.models import db_manager, User
            session = db_manager.get_session()
            try:
                db_user = session.query(User).filter(User.username == username.lower()).first()
                if db_user:
                    # Используем данные из БД (они уже очищены)
                    surname = self._clean_ad_value(db_user.surname) if db_user.surname else ''
                    fst_name = self._clean_ad_value(db_user.fst_name) if db_user.fst_name else ''
                    sec_name = self._clean_ad_value(db_user.sec_name) if db_user.sec_name else ''
                    department = self._clean_ad_value(db_user.department) if db_user.department else ''
                    position = self._clean_ad_value(db_user.position) if db_user.position else ''
                    full_name = db_user._get_full_name_from_parts() or self._clean_ad_value(db_user.full_name) or username
                else:
                    # Fallback на данные из AD
                    surname = ad_info.get('sur_name', '')
                    fst_name = ad_info.get('first_name', '')
                    sec_name = ad_info.get('second_name', '')
                    department = ad_info.get('department', '') or os.environ.get('DEFAULT_USER_DEPARTMENT', '')
                    position = ad_info.get('position', '') or os.environ.get('DEFAULT_USER_POSITION', '')
                    full_name_parts = [surname, fst_name, sec_name]
                    full_name = ' '.join(part for part in full_name_parts if part).strip() or username
            finally:
                session.close()
            
            # Формируем user_info с очищенными данными
            g.user_info = {
                'username': username.lower(),
                'full_name': full_name,
                'surname': surname,
                'fst_name': fst_name,
                'sec_name': sec_name,
                'department': department,
                'position': position,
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
    
    def _clean_ad_value(self, value: Any) -> str:
        """Очистка и валидация значения из AD"""
        if not value:
            return ''
        
        # Преобразуем в строку
        if isinstance(value, (int, float)):
            # Если это число 0 или отрицательное - возвращаем пустую строку
            if value <= 0:
                return ''
            value = str(value)
        
        if not isinstance(value, str):
            value = str(value)
        
        # Убираем пробелы
        value = value.strip()
        
        # Проверяем на мусорные значения
        invalid_values = [
            '000000', '00000', '0000', '000', '00', '0',
            'не указано', 'не найден', 'ошибка', 'error', 'none', 'null',
            'не указано', 'не найден', 'ошибка'
        ]
        
        if value.lower() in invalid_values:
            return ''
        
        # Проверяем на мусорные символы (только цифры или только спецсимволы)
        if value and (value.isdigit() and len(value) <= 3) or (not any(c.isalnum() for c in value)):
            return ''
        
        # Убираем невидимые символы и мусор
        value = ''.join(c for c in value if c.isprintable() or c.isspace())
        value = value.strip()
        
        return value
    
    def _validate_and_clean_ad_info(self, ad_info: Dict[str, Any]) -> Dict[str, str]:
        """Валидация и очистка данных из AD"""
        cleaned = {}
        for key, value in ad_info.items():
            cleaned[key] = self._clean_ad_value(value)
        return cleaned
    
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
                
                # Очищаем и валидируем данные из AD
                surname = self._clean_ad_value(ad_info.get('sur_name', ''))
                fst_name = self._clean_ad_value(ad_info.get('first_name', ''))
                sec_name = self._clean_ad_value(ad_info.get('second_name', ''))
                department = self._clean_ad_value(ad_info.get('department', '')) or os.environ.get('DEFAULT_USER_DEPARTMENT', '')
                position = self._clean_ad_value(ad_info.get('position', '')) or os.environ.get('DEFAULT_USER_POSITION', '')
                
                # Формируем полное имя из валидных частей
                full_name_parts = [surname, fst_name, sec_name]
                full_name = ' '.join(part for part in full_name_parts if part).strip() or username
                
                # Определяем роль
                role = self._determine_user_role(username)
                
                if existing_user:
                    # Обновляем существующего пользователя - обновляем если новое значение валидное
                    updated = False
                    
                    # Обновляем surname если новое значение валидное и отличается
                    if surname and surname != existing_user.surname:
                        existing_user.surname = surname
                        updated = True
                    
                    # Обновляем fst_name если новое значение валидное и отличается
                    if fst_name and fst_name != existing_user.fst_name:
                        existing_user.fst_name = fst_name
                        updated = True
                    
                    # Обновляем sec_name если новое значение валидное и отличается
                    if sec_name and sec_name != existing_user.sec_name:
                        existing_user.sec_name = sec_name
                        updated = True
                    
                    # Обновляем department если новое значение валидное и отличается
                    if department and department != existing_user.department:
                        existing_user.department = department
                        updated = True
                    
                    # Обновляем position если новое значение валидное и отличается
                    if position and position != existing_user.position:
                        existing_user.position = position
                        updated = True
                    
                    # Обновляем full_name если изменились части
                    new_full_name = ' '.join(part for part in [surname, fst_name, sec_name] if part).strip() or username
                    if new_full_name != (existing_user.full_name or ''):
                        existing_user.full_name = new_full_name
                        updated = True
                    
                    # Обновляем principal и realm если не установлены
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
                    # Создаем нового пользователя с очищенными данными
                    new_user = User(
                        username=username.lower(),
                        full_name=full_name,
                        surname=surname,
                        fst_name=fst_name,
                        sec_name=sec_name,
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

