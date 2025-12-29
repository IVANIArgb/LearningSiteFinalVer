"""
Новый модуль аутентификации и получения данных из Active Directory.
Заменяет старый механизм simplified_real_kerberos_auth.
"""
import subprocess
import json
import base64
import re
import getpass
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


def get_username_from_kerberos(auth_header: Optional[str] = None, token: Optional[str] = None) -> Optional[str]:
    """
    Извлекает имя пользователя из Kerberos токена или использует Windows Auth как fallback.
    
    Args:
        auth_header: HTTP заголовок Authorization
        token: Base64-encoded Kerberos токен
        
    Returns:
        Логин пользователя или None
    """
    def _extract_username_from_kerberos_token(token: str) -> Optional[str]:
        """
        Извлекает имя пользователя из Kerberos токена.

        Args:
            token: Base64-encoded Kerberos токен

        Returns:
            Логин пользователя или None
        """
        try:
            # Декодируем base64 токен
            token_bytes = base64.b64decode(token)

            # Пробуем декодировать как строку (упрощенный подход)
            try:
                token_str = token_bytes.decode('utf-8', errors='ignore')
            except Exception:
                token_str = token_bytes.decode('latin-1', errors='ignore')

            # Поиск паттернов имени пользователя в токене
            patterns = [
                r'([a-zA-Z0-9._-]+)@([a-zA-Z0-9._-]+)',  # username@realm
                r'([a-zA-Z0-9._-]+)/',  # username/
                r'([a-zA-Z0-9._-]+)',  # username
            ]

            for pattern in patterns:
                match = re.search(pattern, token_str)
                if match:
                    username = match.group(1)
                    if 3 <= len(username) <= 50:
                        return username

            # Альтернативный подход: поиск в бинарных данных
            username_candidates = re.findall(rb'[a-zA-Z0-9._-]{3,20}', token_bytes)
            for candidate in username_candidates:
                try:
                    candidate_str = candidate.decode('ascii')
                    if candidate_str.lower() not in ['http', 'negotiate', 'kerberos', 'ntlm']:
                        return candidate_str
                except Exception:
                    continue

            return None

        except Exception as e:
            logger.warning(f"Failed to extract username from token: {e}")
            return None

    # Вариант 1: Обработка Kerberos токена из заголовка
    if auth_header:
        if auth_header.startswith('Negotiate '):
            token = auth_header[10:]  # Убираем "Negotiate "
        elif auth_header.startswith('Basic '):
            return None

    # Вариант 2: Обработка токена напрямую
    if token:
        username = _extract_username_from_kerberos_token(token)
        if username:
            return username

    # Вариант 3: Fallback на Windows Auth
    try:
        username = getpass.getuser()
        if username and username.lower() != 'guest':
            return username
    except Exception as e:
        logger.warning(f"Failed to get Windows user: {e}")

    return None


def get_user_info_by_login(login: str) -> dict:
    """
    Функция-обертка для удобного использования класса ADUserInfo

    Args:
        login: Логин пользователя

    Returns:
        dict: Информация о пользователе
    """
    from .ad_user_info import ADUserInfo
    user_info = ADUserInfo(login)
    return user_info.get_user_info()



