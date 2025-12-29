"""
Новый модуль аутентификации и получения данных из Active Directory.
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


class ADUserInfo:
    """
    Класс для поиска информации о пользователе в Active Directory по логину
    """

    def __init__(self, login: str):
        self.login = login
        self.user_data = {}
        self.result = {
            'first_name': '',
            'second_name': '',
            'sur_name': '',
            'department': '',
            'position': ''
        }

    def get_user_info(self) -> dict:
        """
        Основной метод для получения информации о пользователе

        Returns:
            dict: Словарь с информацией о пользователе
        """
        if not self._fetch_user_data():
            logger.warning(f"Failed to fetch AD data for {self.login}")
            return self.result

        self._extract_basic_info()
        self._extract_middle_name()
        self._extract_department()
        self._extract_position()

        return self.result

    def _fetch_user_data(self) -> bool:
        """
        Получает данные пользователя из Active Directory

        Returns:
            bool: Успешно ли получены данные
        """
        command = f'''
        Get-ADUser -Identity "{self.login}" -Properties GivenName, Surname, MiddleName, Name, 
                    DisplayName, Department, Title, Company, Office, Description |
        Select-Object GivenName, Surname, MiddleName, Name, DisplayName, 
                    Department, Title, Company, Office, Description |
        ConvertTo-Json -Depth 1
        '''

        try:
            result = subprocess.run(
                ["powershell", "-Command", command],
                capture_output=True,
                text=True,
                timeout=20,
                encoding='utf-8',
                errors='replace'  # Заменяем невалидные символы вместо ошибки
            )

            # Проверяем, что stdout не None и не пустой
            if result.returncode == 0 and result.stdout and result.stdout.strip():
                self.user_data = json.loads(result.stdout)
                logger.info(f"Successfully fetched AD data for {self.login}")
                return True
            
            if result.stderr:
                logger.warning(f"PowerShell error for {self.login}: {result.stderr}")
            return False

        except subprocess.TimeoutExpired:
            logger.error(f"Timeout while fetching AD data for {self.login}")
            return False
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from AD for {self.login}: {e}")
            return False
        except Exception as e:
            logger.error(f"Exception while fetching AD data for {self.login}: {e}")
            return False

    def _extract_basic_info(self):
        """Извлекает основную информацию о пользователе"""
        # Безопасное извлечение с обработкой None значений
        self.result['first_name'] = self.user_data.get('GivenName') or ''
        self.result['sur_name'] = self.user_data.get('Surname') or ''
        self.result['second_name'] = self.user_data.get('MiddleName') or ''

        # Если имя или фамилия не найдены, пробуем извлечь из полного имени
        full_name = self.user_data.get('Name') or ''
        if full_name and (not self.result['first_name'] or not self.result['sur_name']):
            parsed_name = self._parse_full_name(full_name)
            if not self.result['first_name']:
                self.result['first_name'] = parsed_name['first_name']
            if not self.result['sur_name']:
                self.result['sur_name'] = parsed_name['sur_name']

    def _extract_middle_name(self):
        """Извлекает отчество из различных атрибутов"""
        if self.result['second_name']:
            return

        self.result['second_name'] = self._find_middle_name_in_attributes()

        if not self.result['second_name']:
            full_name = self.user_data.get('Name') or ''
            if full_name:
                name_parts = full_name.split()
                if len(name_parts) >= 3 and self._is_middle_name(name_parts[2]):
                    self.result['second_name'] = name_parts[2]

    def _extract_department(self):
        """Извлекает информацию об отделе"""
        department = self.user_data.get('Department') or ''
        if department:
            self.result['department'] = department
        else:
            self.result['department'] = self._find_department_in_attributes()

    def _extract_position(self):
        """Извлекает информацию о должности"""
        position = self.user_data.get('Title') or ''
        if position:
            self.result['position'] = position
        else:
            self.result['position'] = self._find_position_in_attributes()

    def _find_middle_name_in_attributes(self) -> str:
        """Ищет отчество во всех возможных атрибутах AD"""
        attributes_to_check = ['DisplayName', 'Description']

        for attr in attributes_to_check:
            value = self.user_data.get(attr) or ''
            if value:
                middle_name = self._extract_middle_name_from_text(value)
                if middle_name:
                    return middle_name

        return ''

    def _extract_middle_name_from_text(self, text: str) -> str:
        """Извлекает отчество из текста используя регулярные выражения"""
        if not text:
            return ''

        patterns = [
            r'\b([А-Я][а-я]*ович)\b',
            r'\b([А-Я][а-я]*евич)\b',
            r'\b([А-Я][а-я]*овна)\b',
            r'\b([А-Я][а-я]*евна)\b',
            r'\b([А-Я][а-я]*ич)\b',
            r'\b([А-Я][а-я]*ична)\b'
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)

        return ''

    def _is_middle_name(self, word: str) -> bool:
        """Проверяет, является ли слово отчеством"""
        if not word:
            return False

        middle_name_endings = [
            'ович', 'евич', 'овна', 'евна', 'ич', 'ична'
        ]

        return any(word.lower().endswith(ending) for ending in middle_name_endings)

    def _parse_full_name(self, full_name: str) -> dict:
        """Парсит полное имя на составляющие"""
        if not full_name:
            return {'first_name': '', 'second_name': '', 'sur_name': ''}

        parts = full_name.split()

        if len(parts) == 1:
            return {'first_name': '', 'second_name': '', 'sur_name': parts[0]}
        elif len(parts) == 2:
            return {'first_name': parts[1], 'second_name': '', 'sur_name': parts[0]}
        elif len(parts) == 3:
            if self._is_middle_name(parts[2]):
                return {'first_name': parts[1], 'second_name': parts[2], 'sur_name': parts[0]}
            else:
                return {'first_name': parts[1], 'second_name': '', 'sur_name': parts[0]}
        else:
            for i in range(2, len(parts)):
                if self._is_middle_name(parts[i]):
                    return {
                        'first_name': parts[1],
                        'second_name': parts[i],
                        'sur_name': parts[0]
                    }
            return {'first_name': parts[1], 'second_name': '', 'sur_name': parts[0]}

    def _find_department_in_attributes(self) -> str:
        """Ищет информацию об отделе в различных атрибутах AD"""
        company = self.user_data.get('Company') or ''
        if company and any(word in company.lower() for word in ['отдел', 'департамент', 'управление', 'служба']):
            return company

        office = self.user_data.get('Office') or ''
        if office and any(word in office.lower() for word in ['отдел', 'кабинет', 'офис']):
            return office

        description = self.user_data.get('Description') or ''
        if description:
            dept_patterns = [
                r'отдел[а-я]*\s+([^.,!?]+)',
                r'департамент[а-я]*\s+([^.,!?]+)',
                r'управление[а-я]*\s+([^.,!?]+)',
                r'служб[а-я]*\s+([^.,!?]+)'
            ]

            for pattern in dept_patterns:
                match = re.search(pattern, description, re.IGNORECASE)
                if match and match.group(1):
                    return match.group(1).strip()

        return ''

    def _find_position_in_attributes(self) -> str:
        """Ищет информацию о должности в различных атрибутах AD"""
        description = self.user_data.get('Description') or ''
        if description:
            position_patterns = [
                r'должность[а-я]*\s*:\s*([^.,!?]+)',
                r'позиция[а-я]*\s*:\s*([^.,!?]+)',
                r'([А-Я][а-я]+\s+[А-Я][а-я]+)\s+отдел',
                r'([А-Я][а-я]+\s+[А-Я][а-я]+)\s+департамент'
            ]

            for pattern in position_patterns:
                match = re.search(pattern, description, re.IGNORECASE)
                if match and match.group(1):
                    return match.group(1).strip()

        display_name = self.user_data.get('DisplayName') or ''
        if display_name and any(
                word in display_name.lower() for word in ['инженер', 'менеджер', 'специалист', 'руководитель']):
            return self._extract_position_from_display_name(display_name)

        return ''

    def _extract_position_from_display_name(self, display_name: str) -> str:
        """Извлекает должность из DisplayName"""
        positions = [
            'инженер', 'менеджер', 'специалист', 'руководитель', 'директор',
            'начальник', 'заместитель', 'главный', 'ведущий', 'старший',
            'младший', 'аналитик', 'разработчик', 'администратор', 'координатор'
        ]

        words = display_name.split()
        for i, word in enumerate(words):
            if word.lower() in positions and i > 0:
                if i >= 1 and words[i - 1].lower() in ['ведущий', 'старший', 'младший', 'главный']:
                    return f"{words[i - 1]} {word}"
                return word

        return ''


def get_user_info_by_login(login: str) -> dict:
    """
    Функция-обертка для удобного использования класса

    Args:
        login: Логин пользователя

    Returns:
        dict: Информация о пользователе
    """
    user_info = ADUserInfo(login)
    return user_info.get_user_info()


