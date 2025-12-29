@echo off
echo Восстановление до стабильной версии f426438...
echo.

git checkout f42643860008c592f6ec687bd477c08be4b3f9b9

if %errorlevel% equ 0 (
    echo.
    echo УСПЕШНО! Проект восстановлен.
    echo.
    git log -1 --oneline
) else (
    echo.
    echo Попытка с коротким хешем...
    git checkout f426438
)

echo.
pause


