@echo off
chcp 65001 >nul
title Восстановление до стабильной версии f426438
color 0A

echo.
echo ============================================================
echo   Восстановление проекта до стабильной версии f426438
echo ============================================================
echo.
echo Коммит: f42643860008c592f6ec687bd477c08be4b3f9b9
echo.
pause

cd /d "%~dp0"

echo Выполняю переключение...
git checkout f42643860008c592f6ec687bd477c08be4b3f9b9

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Пробую короткий хеш...
    git checkout f426438
)

if %ERRORLEVEL% EQU 0 (
    echo.
    echo ============================================================
    echo   УСПЕШНО! Проект восстановлен
    echo ============================================================
    echo.
    git log -1 --oneline
    echo.
    echo ВНИМАНИЕ: Вы находитесь в состоянии 'detached HEAD'
    echo Для создания ветки выполните: git checkout -b stable-f426438
) else (
    echo.
    echo ОШИБКА: Не удалось переключиться
    echo Попробуйте выполнить вручную:
    echo   git checkout f42643860008c592f6ec687bd477c08be4b3f9b9
)

echo.
pause


