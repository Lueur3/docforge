"""Tiny translation layer: English source strings, Russian looked up in a dict.

A plain dict keeps translations editable in one file without a build step.
Untranslated text falls back to the English source, so a missing entry degrades
gracefully instead of showing an empty label.
"""
import logging

log = logging.getLogger(__name__)

LANGUAGES = {"ru": "Русский", "en": "English"}
DEFAULT = "ru"

_current = DEFAULT


def current() -> str:
    return _current


def set_language(code: str) -> None:
    global _current
    if code not in LANGUAGES:
        log.warning("Неизвестный язык «%s», используется %s", code, DEFAULT)
        code = DEFAULT
    _current = code
    log.info("Язык интерфейса: %s", code)


def detect_system_language() -> str:
    """Return 'ru' if Windows UI language is Russian, else 'en'."""
    try:
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if (lang_id & 0x3FF) == 0x19:  # LANG_RUSSIAN
            return "ru"
    except Exception:
        pass
    try:
        import locale
        loc = locale.getlocale()[0]
        if loc and loc.lower().startswith("ru"):
            return "ru"
    except Exception:
        pass
    return "en"


def load_language() -> str:
    """Restore the saved language, or auto-detect system language on first launch."""
    from docforge import settings
    saved = settings.get_str("ui/language", "")
    if not saved or saved not in LANGUAGES:
        saved = detect_system_language()
    set_language(saved)
    return _current


def tr(text: str) -> str:
    """Translate a source string into the current language."""
    if _current == "en":
        return text
    return RU.get(text, text)


# English source → Russian. Keys must match the tr() literals exactly.
RU: dict[str, str] = {
    # --- window, common buttons -------------------------------------------
    "Install or repair Microsoft Edge WebView2 Runtime, then restart DocForge.":
        "Установите или восстановите Microsoft Edge WebView2 Runtime и запустите DocForge снова.",
    "Components": "Компоненты",
    "Integration": "Интеграция",
    "Install or check ffmpeg, MiKTeX, Chromium and the core":
        "Установить или проверить ffmpeg, MiKTeX, Chromium и ядро",
    "Explorer context-menu entry and a SendTo shortcut":
        "Пункт в контекстном меню Проводника и ярлык «Отправить»",
    "Log: ": "Лог: ",
    "Interface language": "Язык интерфейса",
    "Switch to light theme": "Переключить на светлую тему",
    "Switch to dark theme": "Переключить на тёмную тему",
    "Theme": "Тема оформления",
    "Browse": "Обзор",
    "Folder": "Папка",
    "Cancel": "Отмена",
    "Save": "Сохранить",
    "Delete": "Удалить",
    "Prepare for removal closes this copy, removes its Explorer shortcuts and verified private components. Unknown files are kept.": "Подготовка закроет эту копию, снимет её интеграцию и удалит подтверждённые собственные компоненты. Неизвестные файлы сохраняются.",
    "Remove settings and logs during preparation": "Удалить настройки и логи при подготовке",
    "Remove private MiKTeX (other programs may use it)": "Удалить собственный MiKTeX (его могут использовать другие программы)",
    "Start cleanup with the selected options?": "Начать очистку с выбранными параметрами?",
    "Cleanup report": "Отчёт об очистке",
    "Wait for the conversion to finish before cleanup.": "Перед очисткой дождитесь завершения конвертации.",
    "Prepare for removal": "Подготовить к удалению",
    "Apply": "Применить",
    "Close": "Закрыть",
    "Continue": "Продолжить",
    "Install": "Установить",
    "Details": "Подробнее",
    "All components installed": "Все компоненты установлены",
    "Install missing": "Установить недостающие",
    "Installed": "Установлено",
    "Not found": "Не найдено",
    "Ready": "Готов к работе",
    "Starting installation...": "Запуск установки...",
    "Installation error: ": "Ошибка установки: ",
    "Open file": "Открыть файл",
    "Open folder": "Открыть папку",
    "No local files were received. Use Browse to select files.": "Локальные файлы не получены. Выберите файлы через «Обзор».",
    "Could not initialize the application. Restart it and check the log.": "Не удалось загрузить приложение. Перезапустите его и проверьте журнал.",
    "Select a result to open.": "Выберите результат для открытия.",
    "The result no longer exists: {path}": "Результат больше не существует: {path}",
    "No supported files found in this folder.": "В выбранной папке не найдено поддерживаемых файлов.",

    # --- input selector ----------------------------------------------------
    "Source file": "Исходный файл",
    "Source files": "Исходные файлы",
    "Files": "Файлы",
    "Add files": "Добавить файлы",
    "Remove from selection": "Убрать из списка",
    "Suggested name before conflict resolution": "Предварительное имя до разрешения конфликтов",
    "Markdown file": "Файл Markdown",
    "Markdown folder": "Папка для Markdown",
    "Output file": "Выходной файл",
    "Output folder": "Папка результата",
    "Image folder": "Папка для изображений",
    "Select image folder": "Выбрать папку для изображений",
    "Output format": "Формат вывода",
    "PDF engine": "PDF-движок",
    "Margins": "Поля страницы",
    "Code highlight style": "Подсветка кода",
    "Conversion settings": "Настройки конвертации",
    "Preset": "Пресет",
    "Delete preset": "Удалить пресет",
    "Save images alongside Markdown": "Извлекать изображения рядом с Markdown",
    "Embedded images are saved in a folder ending in _media.":
        "Для встроенных изображений создаётся папка с суффиксом _media.",
    "PDF conversion reads the text layer only. Use Images for embedded pictures.":
        "Из PDF в Markdown попадает только текстовый слой. Для встроенных картинок используйте раздел «Изображения».",
    "Only embedded raster images are extracted from PDFs. Whole pages and vector graphics are skipped.":
        "Из PDF извлекаются встроенные растровые изображения. Целые страницы и векторные схемы пропускаются.",
    "Speech recognition": "Распознавание речи",
    "MarkItDown sends audio to Google for speech recognition (en-US). This can include recordings inside ZIP archives. Continue only if you can share these recordings.":
        "Для распознавания речи (en-US) MarkItDown отправляет аудио в Google. Это может касаться и записей в ZIP-архивах. Продолжайте, только если эти записи можно передавать сервису.",
    "Path to a file, or several files...": "Путь к файлу или несколько файлов...",
    "Select one or more files (Ctrl+O). Files can also be dropped onto the window.":
        "Выбрать один или несколько файлов (Ctrl+O). Файлы также можно перетащить в окно.",
    "Take every supported file from a folder":
        "Взять все поддерживаемые файлы из папки",
    "Recent files": "Недавние файлы",
    "Nothing yet": "Пока пусто",
    "  (missing)": "  (нет на диске)",
    "Select files": "Выбрать файлы",
    "Select a folder with files": "Выбрать папку с файлами",
    "{n} files: ": "{n} файлов: ",

    # --- queue and results
    "Document processing": "Обработка документов",
    "Processing": "Обработка…",
    "Processing file": "Обработка файла",
    "Queued": "В очереди",
    "In progress": "В работе",
    "Done": "Готово",
    "Failed": "Ошибка",
    "Could not process this file": "Не удалось обработать файл",
    "Skipped": "Пропущено",
    "Cancelled": "Отменено",
    "Queue": "Очередь",
    "Results": "Результаты",
    "Back": "Назад",
    "No embedded images found": "Встроенные изображения не найдены",
    "Source file unavailable": "Исходный файл недоступен",
    "Protected source file": "Защита исходного файла",
    "Processed {n} of {total}": "Обработано {n} из {total}",
    "Processing complete": "Обработка завершена",
    "Processing cancelled": "Обработка отменена",
    "Files interrupted during processing may be incomplete.":
        "Файлы, запись которых была прервана, могут быть неполными.",
    "Completed with errors": "Готово с ошибками",
    "Processing failed": "Ошибка обработки",
    "Check the errors in Details. Go back to change the selection and retry.":
        "Причины ошибок указаны в журнале «Подробнее». Нажмите «Назад», чтобы изменить список и повторить обработку.",
    "Completed with skips": "Есть пропущенные файлы",
    "All files skipped": "Все файлы пропущены",
    "Check the source files and destination. Source files are protected.":
        "Проверьте доступность файлов и путь сохранения. Исходные файлы защищены от перезаписи.",
    "Successful — {ok} of {total}": "Успешно — {ok} из {total}",
    "Cancelling": "Отмена…",

    # --- status log --------------------------------------------------------
    "Open the full conversion log": "Открыть полный лог конвертации",
    "Open the result folder": "Открыть папку с результатом",
    "DocForge — conversion log": "DocForge — лог конвертации",
    "▶ {done} of {total}: {name}": "▶ {done} из {total}: {name}",

    # --- tabs: shared ------------------------------------------------------
    "Input files:": "Входные файлы:",
    "Output file:": "Выходной файл:",
    "Output folder:": "Папка результата:",
    "Path to the result file...": "Путь к файлу результата...",
    "Where to save the result": "Куда сохранить результат",
    "Folder for the finished files": "Папка, куда сложить готовые файлы",
    "Convert": "Конвертировать",
    "Save as": "Сохранить как",
    "Folder for results": "Папка для результатов",
    "Select an input file.": "Укажите входной файл.",
    "Specify where to save the result.": "Укажите, куда сохранить результат.",
    "ℹ Skipped missing files: {n}": "ℹ Пропущено несуществующих файлов: {n}",
    "ℹ Conversion cancelled.": "ℹ Конвертация отменена.",
    "ℹ Cancelling...": "ℹ Отмена...",
    "The application is closing.": "Приложение закрывается.",
    "A conversion is already running. Return to its tab to cancel it.":
        "Конвертация уже выполняется. Для отмены вернитесь на её вкладку.",
    "Cancelling — waiting for current files...": "Отмена — ждём текущие файлы...",
    "Cancelled: {n}. Completed: {ok}; failed: {failed}. Partial results may remain.":
        "Отменено: {n}. Завершено: {ok}; ошибок: {failed}. Частичные результаты могут сохраниться.",
    "ℹ Cancelling — waiting for the files in progress...":
        "ℹ Отмена — ждём завершения текущих файлов...",
    "✗ Could not create the output folder: {e}":
        "✗ Не удалось создать папку результата: {e}",
    "▶ Converting: {name}": "▶ Конвертация: {name}",
    "▶ Batch conversion: {n} files": "▶ Пакетная конвертация: {n} файлов",
    "✓ Done: {ok}, failed: {failed}": "✓ Готово: {ok}, с ошибкой: {failed}",
    "✗ Could not convert files: {failed}": "✗ Не удалось конвертировать файлов: {failed}",
    "✓ Done → {path}": "✓ Готово → {path}",
    "✓ Done: {ok} files → {path}": "✓ Готово: {ok} файлов → {path}",

    # --- MarkItDown tab ----------------------------------------------------
    "Convert any supported file to Markdown with Microsoft MarkItDown.":
        "Конвертация любого поддерживаемого файла в Markdown с помощью Microsoft MarkItDown.",
    "Where to save the result...": "Куда сохранить результат...",
    "Output file (.md):": "Выходной файл (.md):",
    "Extract images into a folder next to the file":
        "Извлекать изображения в папку рядом с файлом",
    "Folder for the finished .md files": "Папка, куда сложить готовые .md",
    "ℹ Images extracted: {n} → {path}": "ℹ Извлечено изображений: {n} → {path}",
    "ℹ Images extracted: {n}": "ℹ Извлечено изображений: {n}",

    # --- Pandoc tab --------------------------------------------------------
    "Two-way conversion of document formats via Pandoc.":
        "Полноценная двунаправленная конвертация форматов документов через Pandoc.",
    "Table of contents (--toc)": "Оглавление (--toc)",
    "Number sections (--number-sections)": "Нумерация разделов (--number-sections)",
    "Code highlight style:": "Подсветка кода:",
    "PDF engine:": "PDF-движок:",
    "Unknown PDF engine. Choose Chromium or LaTeX.": "Неизвестный PDF-движок. Выберите Chromium или LaTeX.",
    "Unknown code highlight style.": "Неизвестный стиль подсветки кода.",
    "MiKTeX is missing required packages. Install them explicitly in MiKTeX Console, then retry. "
    "DocForge does not change automatic installation settings.":
        "В MiKTeX не хватает необходимых пакетов. Установите их явно через MiKTeX Console и повторите. "
        "DocForge не меняет настройку автоматической установки.",
    "Specify margins as a non-negative value with cm, mm or in.":
        "Укажите неотрицательные поля с единицей cm, mm или in.",
    "HTML is printed with its original layout; TOC, section numbering and code highlighting are not applied.":
        "HTML печатается с исходной вёрсткой; оглавление, нумерация разделов и подсветка кода не применяются.",
    "Some document options are not supported by this output format and are ignored.":
        "Часть параметров документа не поддерживается этим форматом и не применяется.",
    "The table of contents is generated or refreshed by the document editor.":
        "Оглавление создаётся или обновляется в редакторе документа.",
    "Margins:": "Поля страницы:",
    "Presets:": "Пресеты:",
    "Preset name:": "Название пресета:",
    "My preset": "Мой пресет",
    "Output format:": "Формат вывода:",
    "Settings ▸": "Настройки ▸",
    "Settings ▾": "Настройки ▾",
    "Settings": "Настройки",
    "— Select preset —": "— Выберите пресет —",
    "Delete preset «{name}»?": "Удалить пресет «{name}»?",
    "No recent files": "Нет недавних файлов",
    "Preset:": "Пресет:",
    "A ready-made set of settings — applied on selection":
        "Готовый набор настроек — применяется при выборе",
    "Save the current settings as a preset":
        "Сохранить текущие настройки как пресет",
    "Delete the selected preset (built-in ones cannot be removed)":
        "Удалить выбранный пресет (встроенные удалить нельзя)",
    "— none —": "— не выбран —",
    "Save preset": "Сохранить пресет",
    "Name:": "Название:",
    "Preset not saved": "Пресет не сохранён",
    "Preset not deleted": "Пресет не удалён",
    "Table of contents": "Оглавление",
    "Number sections": "Нумерация разделов",
    "Code highlighting:": "Подсветка кода:",
    "PDF — engine:": "PDF — движок:",
    "margins:": "поля:",
    "For example: 2cm, 1.5cm, 1in, 20mm. Empty — the engine's own margins.":
        "Например: 2cm, 1.5cm, 1in, 20mm. Пусто — поля движка по умолчанию.",
    "Chromium (browser-style)": "Chromium (как браузер)",
    "xelatex (LaTeX)": "xelatex (LaTeX)",
    "▶ Converting to .{ext}: {name}": "▶ Конвертация в .{ext}: {name}",
    "▶ Batch conversion to .{ext}: {n} files":
        "▶ Пакетная конвертация в .{ext}: {n} файлов",
    "▶ PDF engine: {engine}": "▶ PDF-движок: {engine}",
    "ℹ Images extracted to: {path}": "ℹ Картинки извлечены в: {path}",
    "ℹ Note: Large HTML file ({size} MB). If conversion is slow or memory-heavy, the MarkItDown tab is recommended.":
        "ℹ Большой HTML-файл ({size} МБ). Если конвертация медленная или требует много памяти, рекомендуется вкладка MarkItDown.",

    # --- Images tab --------------------------------------------------------
    "Where to save the images...": "Куда сохранить изображения...",
    "Extracting images from files (docx, pptx, pdf, epub and others)":
        "Извлечение изображений из файлов (docx, pptx, pdf, epub и др.)",
    "Image folder:": "Папка для изображений:",
    "Folder for the per-file image folders:":
        "Папка для подпапок с изображениями:",
    "Where to save the images...": "Куда сохранить картинки...",
    "Save folder (the <file>_images name is added automatically)":
        "Папка для сохранения (имя <файл>_images добавляется само)",
    "Extract images": "Извлечь изображения",
    "Images": "Изображения",
    "Select a save folder": "Выбрать папку для сохранения",
    "Specify a folder for the images.": "Укажите папку для изображений.",
    "▶ Extracting from: {name}": "▶ Извлечение из: {name}",
    "▶ Batch extraction: {n} files": "▶ Пакетное извлечение: {n} файлов",
    "ℹ Extraction cancelled.": "ℹ Извлечение отменено.",
    "✓ Images extracted: {n} → {path}": "✓ Извлечено изображений: {n} → {path}",
    "ℹ No embedded images found in the file.":
        "ℹ В файле не найдено встроенных изображений.",
    "✓ Processed: {ok}, failed: {failed}": "✓ Обработано: {ok}, с ошибкой: {failed}",
    "✗ Could not process files: {failed}": "✗ Не удалось обработать файлов: {failed}",

    # --- overwrite protection ---------------------------------------------
    "Unknown conflict policy.": "Неизвестный способ обработки конфликтов.",
    "Input file is missing or unavailable: {path}": "Исходный файл отсутствует или недоступен: {path}",
    "Skipped to protect a source file: {path}": "Пропущено для защиты исходного файла: {path}",
    "No safe input files to process. Change the selection or output path.":
        "Нет файлов для безопасной обработки. Измените выбор или путь результата.",
    "Conflicting results: {n} of {total}.\nSave alongside or overwrite existing results? Jobs with the same target will receive distinct names. Source files are always protected.":
        "Конфликтующие результаты: {n} из {total}.\nСохранить рядом или перезаписать существующие результаты? Задания с одинаковым путём получат разные имена. Исходные файлы всегда защищены.",
    "Path conflict": "Совпадение путей",
    "The result file is the same as the source — converting would destroy the "
    "original.\n\nChange the output path.":
        "Файл результата совпадает с исходным — конвертация уничтожила бы оригинал.\n\n"
        "Измените путь результата.",
    "Skipped files: {n} — the result would have replaced the source file.":
        "Пропущено файлов: {n} — результат совпал бы с исходным файлом.",
    "The result already exists": "Результат уже существует",
    "Results already exist": "Результаты уже существуют",
    "File": "Файл",
    "Folder ": "Папка",
    "{what} already exists:\n{path}": "{what} уже существует:\n{path}",
    "Save alongside as «{name}» or overwrite?":
        "Сохранить рядом как «{name}» или перезаписать?",
    "Save as {name}": "Сохранить как {name}",
    "Overwrite": "Перезаписать",
    "Already exists: {n} of {total}.": "Уже существует: {n} из {total}.",
    "Already exists: {n} of {total}.\nSave them alongside under free names, or overwrite?":
        "Уже существует: {n} из {total}.\nСохранить их рядом под свободными именами или перезаписать?",
    "Save them alongside under free names, or overwrite?":
        "Сохранить их рядом под свободными именами или перезаписать?",
    "Save alongside": "Сохранить рядом",

    # --- components and integration ----------------------------------------
    "The conversion core is included. Additional components can be installed separately.":
        "Ядро входит в DocForge. Дополнительные компоненты можно установить по отдельности.",
    "Conversion core": "Ядро конвертации",
    "MarkItDown, Pandoc and PyMuPDF": "MarkItDown, Pandoc и PyMuPDF",
    "PDF output with HTML and CSS styling": "Создание PDF с вёрсткой HTML и CSS",
    "PDF via LaTeX, including formulas": "PDF через LaTeX, в том числе с формулами",
    "Audio processing in MarkItDown": "Обработка аудио в MarkItDown",
    "Installing component...": "Установка компонента…",
    "Conversion core ready": "Ядро готово к работе",
    "Check the conversion core": "Проверьте ядро конвертации",
    "Check failed": "Сбой проверки",
    "Built in": "Встроено",
    "Source": "Источник",
    "Location": "Расположение",
    "Download": "Загрузка",
    "Install to": "Папка установки",
    "Windows integration": "Интеграция с Windows",
    "Explorer shortcuts are available only to the current user. No administrator rights are needed.":
        "Ярлыки Проводника доступны только текущему пользователю. Права администратора не нужны.",
    "Explorer context menu": "Контекстное меню Проводника",
    "Right-click a file to open it in DocForge.": "Открывать файл в DocForge по правому клику.",
    "Send to menu": "Меню «Отправить»",
    "Send multiple files to one DocForge window.": "Передавать несколько файлов в одно окно DocForge.",
    "Removal options": "Подготовка к удалению",
    "When running from source, only Explorer shortcuts are removed.":
        "При запуске из исходников удаляются только ярлыки Проводника.",
    "Remove Explorer shortcuts for this copy?": "Удалить ярлыки Проводника этой копии?",
    "Please wait...": "Подождите…",
    "Unsaved changes": "Есть несохранённые изменения",
    "Current user": "Текущий пользователь",
    "DocForge — components": "DocForge — компоненты",
    "ffmpeg — audio and video in the MarkItDown tab":
        "ffmpeg — аудио и видео во вкладке MarkItDown",
    "MiKTeX — PDF output in the Pandoc tab (LaTeX engine)":
        "MiKTeX — вывод в PDF во вкладке Pandoc (движок LaTeX)",
    "Chromium — HTML/CSS styling for PDF output":
        "Chromium — PDF вёрстка веб-страницей",
    "Install or check components": "Установить или проверить компоненты",
    "Entry in the context menu": "Пункт в контекстном меню Проводника",
    "Right-click a file → the entry opens DocForge with it.":
        "Правый клик по файлу открывает его в DocForge.",
    "Drop files here": "Перетащите файлы сюда",
    "Supported formats will be routed automatically":
        "Поддерживаемые форматы определятся автоматически",

    # --- integration dialog ------------------------------------------------
    "DocForge — Windows integration": "DocForge — интеграция с Windows",
    "Optional Explorer shortcuts. Entries are created for the current user only "
    "(HKCU), no administrator rights needed — untick to remove them.":
        "Необязательные ярлыки в Проводнике. Записи создаются только для текущего "
        "пользователя (HKCU), права администратора не нужны — снимите галочку, "
        "чтобы удалить.",
    "«{label}» entry in the context menu": "Пункт «{label}» в контекстном меню",
    "Right-click a file → the entry opens DocForge with it. "
    "Supported extensions: {n}.":
        "Правый клик по файлу → пункт открывает DocForge с этим файлом. "
        "Поддерживаемых расширений: {n}.",
    "DocForge shortcut in the SendTo menu": "Ярлык DocForge в меню «Отправить»",
    "Right-click → Send to → DocForge. Handier for several files at once: "
    "they open in one window as a single list.":
        "Правый клик → «Отправить» → DocForge. Для нескольких файлов сразу это "
        "удобнее: они открываются в одном окне одним списком.",
    "context-menu entry added": "пункт контекстного меню добавлен",
    "context-menu entry removed": "пункт контекстного меню удалён",
    "SendTo shortcut created": "ярлык «Отправить» создан",
    "SendTo shortcut removed": "ярлык «Отправить» удалён",
    "No changes.": "Изменений нет.",
    "Integration error": "Ошибка интеграции",

    # --- file dialogs ------------------------------------------------------
    "Supported files": "Поддерживаемые файлы",
    "Files with images": "Файлы с изображениями",
    "All files": "Все файлы",

    # --- errors (core/errors.py) -------------------------------------------
    "no write permission — the file may be open in another program ({e})":
        "нет прав на запись — возможно, файл открыт в другой программе ({e})",
    "file or folder not found ({e})": "файл или папка не найдены ({e})",
    "file system error ({e})": "ошибка файловой системы ({e})",
    "cancelled by the user": "отменено пользователем",

    # --- engine errors (core/pandoc.py) ------------------------------------
    "the Chromium engine is not installed — install it under Components":
        "движок Chromium не установлен — установите его в разделе «Компоненты»",
    "PDF output needs a LaTeX engine — install MiKTeX (https://miktex.org), "
    "the app will find it automatically":
        "для вывода в PDF нужен LaTeX-движок — установите MiKTeX "
        "(https://miktex.org), приложение найдёт его автоматически",
    "MiKTeX seems to be missing LaTeX packages: open MiKTeX Console → Settings "
    "and enable 'Always install missing packages on-the-fly'":
        "похоже, MiKTeX не хватает LaTeX-пакетов: откройте MiKTeX Console → "
        "Settings и включите 'Always install missing packages on-the-fly'",
    "Pandoc exceeded the memory limit (4 GB). For large HTML documents, please use the MarkItDown tab.":
        "Pandoc превысил лимит памяти (4 ГБ). Для больших HTML-документов используйте вкладку MarkItDown.",
    "Pandoc is missing. Reinstall DocForge, or restore Pandoc in the project environment when running from source.":
        "Pandoc отсутствует. Переустановите DocForge или восстановите Pandoc в окружении проекта при запуске из исходников.",

    # --- presets (core/presets.py) -----------------------------------------
    "Print-ready — PDF, 2 cm margins": "Для печати — PDF, поля 2 см",
    "Word document — with a table of contents": "Документ Word — с оглавлением",
    "For an LLM — Markdown": "Для LLM — Markdown",
    "A preset name cannot be empty": "Имя пресета не может быть пустым",
    "«{name}» is a built-in preset, choose another name":
        "«{name}» — встроенный пресет, выберите другое имя",
    "«{name}» is a built-in preset and cannot be deleted":
        "«{name}» — встроенный пресет, его нельзя удалить",

    # --- highlight styles / formats ----------------------------------------
    "Default": "По умолчанию",
    "No highlighting": "Без подсветки",
    "Plain Text": "Обычный текст",

    # --- installer progress ------------------------------------------------
    "Installing MarkItDown from pypi.org...": "Установка MarkItDown с pypi.org...",
    "Installing pypandoc from pypi.org...": "Установка pypandoc с pypi.org...",
    "Installing PyMuPDF from pypi.org...": "Установка PyMuPDF с pypi.org...",
    "Downloading Pandoc from github.com/jgm/pandoc (may take a minute)...":
        "Загрузка Pandoc с github.com/jgm/pandoc (может занять минуту)...",
    "Installing ffmpeg (imageio-ffmpeg) from pypi.org...":
        "Установка ffmpeg (imageio-ffmpeg) с pypi.org...",
    "Installing MiKTeX via winget (may take 5–10 minutes)...":
        "Установка MiKTeX через winget (может занять 5–10 минут)...",
    "Installing Playwright from pypi.org...": "Установка Playwright с pypi.org...",
    "Downloading Chromium (~150 MB, may take a few minutes)...":
        "Загрузка Chromium (~150 МБ, может занять несколько минут)...",
    "winget is unavailable. Install the component manually (id: {id}).":
        "winget недоступен. Установите компонент вручную (id: {id}).",
    "Playwright driver not found. Install Playwright or run 'playwright install chromium' manually.":
        "Драйвер Playwright не найден. Установите Playwright или запустите 'playwright install chromium' вручную.",

    # --- UI & Theme --------------------------------------------------------
    "Convert to Markdown": "Преобразование в Markdown",
    "Conversion": "Конвертация",
    "Image extraction": "Извлечение изображений",
    "Interface language": "Язык интерфейса",
    "Switch to light theme": "Переключить на светлую тему",
    "Switch to dark theme": "Переключить на тёмную тему",
    "Drop files here": "Перетащите файлы сюда",
    "Supported formats will be routed automatically":
        "Поддерживаемые форматы определятся автоматически",
    "Open": "Открыть",
    "Open file": "Открыть файл",
    "Open folder": "Открыть папку",
    "Checking...": "Проверка...",
    "MarkItDown + Pandoc + PyMuPDF — conversion core": "MarkItDown + Pandoc + PyMuPDF — ядро конвертации",
    "Needs attention": "Нужна проверка",
    "All components ready": "Все компоненты готовы",
    "Check again": "Проверить снова",
    "Checking local operations...": "Проверяются локальные операции...",
    "Check complete. Expand a component for its version and location.":
        "Проверка завершена. Раскройте компонент, чтобы увидеть версию и расположение.",
    "Component checks run local operations. Existing tools and shared browser caches remain external to DocForge.":
        "Проверяются локальные операции. Существующие инструменты и общие кеши браузеров не принадлежат DocForge.",
    "Included with DocForge": "В составе DocForge",
    "Installed by DocForge": "Установлен DocForge",
    "Existing shared installation": "Существующая общая установка",
    "Ownership not confirmed": "Принадлежность не подтверждена",
    "Application bundle": "Поставка приложения",
    "Unverified private directory": "Собственный каталог без подтверждения установки",
    "External path or shared browser cache": "Внешний путь или общий кеш браузеров",
    "Legacy application directory": "Старый каталог приложения",
    "Existing installation / Python environment": "Существующая установка / окружение Python",
    "Compatible Playwright browser revision not found": "Совместимая с Playwright версия Chromium не найдена",
    "Pandoc binary not found": "Бинарник Pandoc не найден",
    "Log: ": "Лог: ",
    "Context menu entry in Explorer and \"Send to\"":
        "Пункт в контекстном меню Проводника и «Отправить»",

    # --- Explorer verb -----------------------------------------------------
    "Convert with DocForge": "Конвертировать через DocForge",

    # --- language switch ---------------------------------------------------
    "Language changed": "Язык изменён",
    "The interface language has been changed. Restart DocForge to apply it.":
        "Язык интерфейса изменён. Перезапустите DocForge, чтобы применить.",
    # Component installation
    'Install ffmpeg': 'Установить ffmpeg',
    'Install Chromium': 'Установить Chromium',
    'Install separate MiKTeX': 'Установить отдельный MiKTeX',
    'Cancel installation': 'Отменить установку',
    'Cancelling installation...': 'Отмена установки...',
    'Installation is running. You can close this dialog.': 'Идёт установка. Это окно можно закрыть.',
    'The conversion core is included with DocForge. If it is damaged, reinstall the application. For source runs, use the project environment.': 'Ядро входит в DocForge. При повреждении переустановите приложение. Для запуска из исходников используйте окружение проекта.',
    'miktex.org + CTAN — separate portable MiKTeX with LaTeX packages. Existing installations and automatic package settings are preserved. Download may exceed 500 MB.': 'miktex.org + CTAN — отдельный переносимый MiKTeX с пакетами LaTeX. Существующие установки и настройки автоустановки сохраняются. Загрузка может превышать 500 МБ.',
    'cdn.playwright.dev — the browser version required by the bundled Playwright. Only the DocForge folder is used.': 'cdn.playwright.dev — версия браузера для встроенного Playwright. Используется только папка DocForge.',
    'Component folders must not contain links or junctions.': 'Папки компонентов не должны содержать ссылки или точки соединения.',
    'Another component installation is running.': 'Уже идёт установка другого компонента.',
    'This component is already ready.': 'Этот компонент уже готов к работе.',
    'The component folder already exists. Its files were preserved. Restore the component manually before retrying.': 'Папка компонента уже существует. Её файлы сохранены. Восстановите компонент вручную перед повторной попыткой.',
    'Unknown installable component.': 'Неизвестный компонент для установки.',
    'The download redirected to an insecure address.': 'Источник перенаправил загрузку на незащищённый адрес.',
    'The download exceeds the allowed size.': 'Размер загрузки превышает допустимый.',
    'Downloaded {received} MB of {total} MB': 'Загружено {received} МБ из {total} МБ',
    'The download was interrupted. Retry the installation.': 'Загрузка прервана. Повторите установку.',
    'The downloaded file failed SHA-256 verification. Retry the installation.': 'Загруженный файл не прошёл проверку SHA-256. Повторите установку.',
    'The archive exceeds the allowed size.': 'Размер архива превышает допустимый.',
    'The archive contains an unsafe path.': 'Архив содержит небезопасный путь.',
    'Installation timed out. Retry the installation.': 'Время установки истекло. Повторите установку.',
    'The bundled Playwright driver is missing. Reinstall DocForge.': 'Встроенный драйвер Playwright отсутствует. Переустановите DocForge.',
    'Downloading MiKTeX packages...': 'Загрузка пакетов MiKTeX...',
    'Installing a separate portable MiKTeX...': 'Установка отдельного переносимого MiKTeX...',
    'Installing the LaTeX packages required by DocForge...': 'Установка пакетов LaTeX для DocForge...',
    'Downloading the selected component...': 'Загрузка выбранного компонента...',
    'Checking the installed component with a real operation...': 'Проверка установленного компонента реальной операцией...',
    'The installed component failed its operation check.': 'Установленный компонент не прошёл проверку работы.',
    'Installation complete. The component is ready.': 'Установка завершена. Компонент готов к работе.',
    'Installation cancelled. You can retry.': 'Установка отменена. Её можно повторить.',
    'Installation failed. You can retry.': 'Установка не выполнена. Её можно повторить.',
    'Wait for the conversion to finish before installing components.': 'Дождитесь завершения конвертации перед установкой компонентов.',
    'Wait for the component installation to finish.': 'Дождитесь завершения установки компонента.',
    'Check the components before installing.': 'Перед установкой выполните проверку компонентов.',


    "MiKTeX did not create an isolated portable installation.": "MiKTeX не создал изолированную переносимую установку.",
    "MiKTeX preparation needs Pandoc. Restore the conversion core first.": "Для подготовки MiKTeX нужен Pandoc. Сначала восстановите ядро конвертации.",

}
