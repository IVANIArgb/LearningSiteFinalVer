# REFACTOR CHANGES - Документация изменений

## Обзор рефакторинга

Проект был реорганизован для улучшения структуры и поддержки кода. Все функциональные возможности сохранены.

## Новая структура директорий

### Созданные директории:
- `/database` - все файлы, связанные с базой данных
- `/auth` - все файлы аутентификации
- `/tests` - тестовые файлы
- `/docs` - документация

## Перемещенные файлы

### В `/database`:
- `models.py` - модели SQLAlchemy (User, Course, Lesson, и т.д.)
- `migrate_add_user_fields.py` - скрипт миграции
- `simple_init_kerberos_db.py` - инициализация БД
- `users_courses.db` - файл базы данных (если существует)

### В `/auth`:
- `auth_script.py` - основной скрипт аутентификации
- `ad_user_info.py` - получение данных из Active Directory
- `new_auth.py` - новый механизм аутентификации
- `real_kerberos_auth.py` - реальная Kerberos аутентификация
- `simplified_real_kerberos_auth.py` - упрощенная Kerberos аутентификация

### В `/tests`:
- `test_auth.py` - тесты аутентификации
- `test_database.py` - тесты базы данных
- `test_role_system.py` - тесты системы ролей

### В `/docs`:
- Все `.md` файлы из корня проекта
- Файлы из `doc's & md's/`

## Обновленные импорты

### В файлах `backend/`:
Все импорты обновлены для использования новой структуры:

**Было:**
```python
from .models import db_manager, User
from .auth_script import get_username_from_kerberos
from .ad_user_info import get_user_info_by_login
```

**Стало:**
```python
from database.models import db_manager, User
from auth.auth_script import get_username_from_kerberos
from auth.ad_user_info import get_user_info_by_login
```

### В файлах `database/`:
```python
from auth.ad_user_info import get_user_info_by_login
```

### В файлах `auth/`:
```python
from database.models import db_manager, User
```

## Изменения в путях к БД

База данных теперь находится в `/database/users_courses.db` вместо `/backend/users_courses.db`.

Обновлен `DatabaseManager` в `database/models.py`:
```python
database_dir = os.path.dirname(__file__)
db_path = os.path.join(database_dir, 'users_courses.db')
```

## Как запускать проект после рефакторинга

### 1. Обновление импортов
Все импорты должны быть обновлены. Если обнаружены ошибки импорта, используйте:

```bash
# Проверка импортов
python -m py_compile backend/*.py
python -m py_compile database/*.py
python -m py_compile auth/*.py
```

### 2. Запуск приложения
```bash
python run.py
```

### 3. Инициализация БД
```bash
cd database
python recreate_databases.py
```

## Структура БД после рефакторинга

Структура БД не изменилась. Все таблицы остаются такими же:
- `users` - пользователи
- `courses` - курсы
- `lessons` - уроки
- `user_course_progress` - прогресс по курсам
- `user_lesson_progress` - прогресс по урокам
- `questions` - вопросы
- `answers` - ответы
- `question_attachments` - вложения к вопросам
- `answer_attachments` - вложения к ответам
- `kerberos_sessions` - Kerberos сессии

## Обратная совместимость

Для обеспечения обратной совместимости, старые файлы в `backend/` могут оставаться до полной проверки работоспособности. После успешного тестирования их можно удалить.

## Резервная копия

Все оригинальные файлы сохранены в `.backup_refactor/` (если была создана резервная копия).

## Известные проблемы

1. Если возникают ошибки импорта, убедитесь, что все пути обновлены
2. Путь к БД изменился - проверьте конфигурацию
3. Некоторые старые скрипты могут требовать обновления путей

## Следующие шаги

1. Протестировать все функции приложения
2. Проверить работу аутентификации
3. Проверить работу API
4. Убедиться, что все страницы открываются
5. После успешного тестирования удалить старые файлы из `backend/`

## Контакты

При возникновении проблем проверьте:
- Логи в `backend/logs/app.log`
- Конфигурацию в `backend/config.py`
- Структуру БД через `database/recreate_databases.py`



