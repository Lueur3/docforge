"""Bridge between Python backend and pywebview JavaScript frontend."""
import json
import logging
import os
import sys
import subprocess
import threading
from pathlib import Path
from typing import Any, Optional

import webview

from docforge import i18n, settings
from docforge.core import chromium, components, conflicts, ffmpeg, images, latex, pandoc, presets
from docforge.core.batch import BatchRunner, Job, pool_size
from docforge.core.file_filters import IMAGES_EXTS, MARKITDOWN_EXTS, PANDOC_EXTS
from docforge.core.installer import (
    SetupWorker,
    install_options,
)
from docforge.core.markitdown import convert_to_markdown
from docforge.core.pandoc import FORMATS, HIGHLIGHT_STYLES, PandocOptions
from docforge.core.paths import get_resource_path, same_file, user_data_dir
from docforge.core.scanner import scan_folder
from docforge.core import winintegration as wi
from docforge.i18n import tr

log = logging.getLogger(__name__)

# Extensions offered in the Explorer context menu
MENU_EXTS = sorted({f".{e}" for e in PANDOC_EXTS + MARKITDOWN_EXTS})


class Api:
    """Methods exposed directly to the JS frontend via window.pywebview.api."""

    def __init__(self, incoming_files: list[str] | None = None) -> None:
        self._window: Optional[webview.Window] = None
        self._incoming_files = incoming_files or []
        self._pending_files = list(self._incoming_files)
        self._incoming_lock = threading.Lock()
        self._frontend_ready = False
        self._runner: Optional[BatchRunner] = None
        self._setup_worker: Optional[SetupWorker] = None
        self._last_result: str = ""
        self._last_tab: str = ""
        self._batch_lock = threading.Lock()
        self._closing = threading.Event()
        self._close_ready = threading.Event()
        self._components_lock = threading.Lock()
        self._components_state = None

    def set_window(self, window: webview.Window) -> None:
        self._window = window

    def _target_tab(self, paths: list[str]) -> str:
        if not paths:
            return "markitdown"
        ext = Path(paths[0]).suffix.lower().lstrip(".")
        order = [
            ("pandoc", PANDOC_EXTS),
            ("markitdown", MARKITDOWN_EXTS),
            ("images", IMAGES_EXTS),
        ]
        return next((t for t, exts in order if ext in exts), "markitdown")

    def load_incoming_files(self, paths: list[str]) -> None:
        """Called when files arrive via CLI or from SingleInstanceServer."""
        if not paths:
            return
        with self._incoming_lock:
            self._pending_files.extend(paths)
            ready = self._frontend_ready
        log.info("Добавлено во входящую очередь %d файлов", len(paths))
        if ready:
            self.notify_js("onIncomingFilesAvailable")

    def take_incoming_files(self) -> dict[str, Any]:
        """Drain only after the frontend has finished applying initial settings."""
        with self._incoming_lock:
            self._frontend_ready = True
            paths = list(dict.fromkeys(self._pending_files))
            self._pending_files.clear()
        return {"paths": paths, "tab": self._target_tab(paths)}

    def on_drop(self, event: dict[str, Any]) -> None:
        """Receive native file paths supplied by pywebview's DOM bridge."""
        paths = [file["pywebviewFullPath"]
                 for file in event.get("dataTransfer", {}).get("files", [])
                 if file.get("pywebviewFullPath") and os.path.isfile(file["pywebviewFullPath"])]
        if paths:
            self.load_incoming_files(paths)
        else:
            self.notify_js("onMessage", tr("No local files were received. Use Browse to select files."))

    def notify_js(self, event_name: str, data: Any = None) -> None:
        """Evaluate JS callback on window.docforge."""
        if self._window is None:
            return
        payload = json.dumps(data, ensure_ascii=False)
        code = f"if (window.docforge && window.docforge.{event_name}) {{ window.docforge.{event_name}({payload}); }}"
        try:
            self._window.evaluate_js(code)
        except Exception as e:
            log.debug("Ошибка вызова JS (%s): %s", event_name, e)

    # ----------------------------------------------------------- Initial State

    def get_initial_state(self) -> dict[str, Any]:
        """Provide full initial state on frontend load."""
        curr_lang = i18n.current()
        active_presets = presets.user_presets()
        merged_presets = {
            name: p.to_dict() for name, p in presets.BUILTIN.items()
        }
        merged_presets.update({
            name: p.to_dict() for name, p in active_presets.items()
        })

        formats_list = [
            {"label": tr(label), "raw_label": label, "writer": writer, "ext": ext,
             "options": pandoc.supported_options(writer)}
            for label, writer, ext, _ in FORMATS
        ]

        styles_list = [{"label": tr(label), "value": value} for label, value in HIGHLIGHT_STYLES]

        menu_installed = (
            any(wi.context_menu_installed(ext) for ext in MENU_EXTS)
            if sys.platform == "win32"
            else False
        )
        sendto_installed = (
            wi.sendto_installed() if sys.platform == "win32" else False
        )

        log_path = user_data_dir() / "logs" / "docforge.log"

        return {
            "version": "2.0.0",
            "batch": self.get_batch_state(),
            "language": curr_lang,
            "translations": i18n.RU,
            "languages": [
                {"code": code, "title": title}
                for code, title in i18n.LANGUAGES.items()
            ],
            "formats": formats_list,
            "input_extensions": {"pandoc": PANDOC_EXTS, "markitdown": MARKITDOWN_EXTS, "images": IMAGES_EXTS},
            "highlight_styles": styles_list,
            "presets": merged_presets,
            "builtin_preset_names": list(presets.BUILTIN.keys()),
            "recent": {
                "markitdown": settings.get_recent("markitdown"),
                "pandoc": settings.get_recent("pandoc"),
                "images": settings.get_recent("images"),
            },
            "settings": {
                "ui/theme": settings.get_str("ui/theme", "dark"),
                "markitdown/extract_images": settings.get_bool("markitdown/extract_images", True),
                "pandoc/format": settings.get_str("pandoc/format", "md"),
                "pandoc/toc": settings.get_bool("pandoc/toc", False),
                "pandoc/number_sections": settings.get_bool("pandoc/number_sections", False),
                "pandoc/highlight": settings.get_str("pandoc/highlight", ""),
                "pandoc/engine": settings.get_str("pandoc/engine", "chromium"),
                "pandoc/margin": settings.get_str("pandoc/margin", "2cm"),
                "pandoc/last_preset": settings.get_str("pandoc/last_preset", ""),
            },
            "components": self.check_components(refresh=False),
            "windows_integration": {
                "context_menu": menu_installed,
                "sendto": sendto_installed,
                "supported_count": len(MENU_EXTS),
            },
            "incoming_files": self._incoming_files,
            "incoming_tab": self._target_tab(self._incoming_files),
            "log_file": str(log_path),
            "platform": sys.platform,
        }

    # ---------------------------------------------------------- File Selection

    def browse_files(self, tab: str) -> list[str]:
        """Open native multi-file picker for the given tab."""
        if self._window is None:
            return []

        if tab == "pandoc":
            exts = PANDOC_EXTS
            spec = f"Supported Files (*.{';*.'.join(exts)})"
        elif tab == "images":
            exts = IMAGES_EXTS
            spec = f"Files with Images (*.{';*.'.join(exts)})"
        else:
            exts = MARKITDOWN_EXTS
            spec = f"Supported Files (*.{';*.'.join(exts)})"

        types = (spec, "All Files (*.*)")
        last_dir = settings.last_dir()
        if not last_dir or not os.path.isdir(last_dir):
            last_dir = str(Path.home())
        try:
            selected = self._window.create_file_dialog(
                dialog_type=webview.OPEN_DIALOG,
                directory=last_dir,
                allow_multiple=True,
                file_types=types,
            )
        except Exception as e:
            log.warning("Ошибка вызова диалога выбора файлов (%s): %s", tab, e)
            return []
        if not selected:
            return []

        paths = list(selected)
        settings.remember_dir(paths[0])
        settings.push_recent(tab, paths)
        return paths

    def browse_folder(self, tab: str) -> dict[str, Any]:
        """Open native folder picker and scan for supported files."""
        if self._window is None:
            return {"folder": "", "files": []}

        last_dir = settings.last_dir()
        if not last_dir or not os.path.isdir(last_dir):
            last_dir = str(Path.home())
        try:
            selected = self._window.create_file_dialog(
                dialog_type=webview.FOLDER_DIALOG,
                directory=last_dir,
            )
        except Exception as e:
            log.warning("Ошибка вызова диалога выбора папки (%s): %s", tab, e)
            return {"folder": "", "files": []}
        if not selected:
            return {"folder": "", "files": []}

        folder = selected[0]
        if tab == "pandoc":
            exts = PANDOC_EXTS
        elif tab == "images":
            exts = IMAGES_EXTS
        else:
            exts = MARKITDOWN_EXTS

        files = scan_folder(folder, exts, recursive=False)
        if files:
            settings.remember_dir(files[0])
            settings.push_recent(tab, files)
        return {"folder": folder, "files": files}

    def browse_output(self, current_path: str, is_dir: bool, ext: str = "") -> str:
        """Browse destination file or folder."""
        if self._window is None:
            return ""

        directory = ""
        save_name = ""
        if current_path:
            p = Path(current_path)
            if is_dir:
                directory = str(p if p.is_dir() else p.parent)
            else:
                directory = str(p.parent)
                save_name = p.name
        else:
            directory = settings.last_dir() or str(Path.home())

        if not directory or not os.path.isdir(directory):
            directory = str(Path.home())

        try:
            if is_dir:
                res = self._window.create_file_dialog(
                    dialog_type=webview.FOLDER_DIALOG,
                    directory=directory,
                )
                return res[0] if res else ""

            file_types = (f"Target (*.{ext})", "All Files (*.*)") if ext else ("All Files (*.*)",)
            res = self._window.create_file_dialog(
                dialog_type=webview.SAVE_DIALOG,
                directory=directory,
                save_filename=save_name,
                file_types=file_types,
            )
            return res if isinstance(res, str) else (res[0] if res else "")
        except Exception as e:
            log.warning("Ошибка вызова диалога сохранения: %s", e)
            return ""

    def compute_output_path(self, input_paths: list[str], tab: str, ext: str = "md") -> dict[str, Any]:
        """Compute automatic output path when inputs change."""
        if not input_paths:
            return {"path": "", "is_dir": False}

        is_batch = len(input_paths) > 1
        first = Path(input_paths[0])
        if tab == "images":
            if is_batch:
                return {"path": str(first.parent), "is_dir": True}
            return {"path": str(first.with_suffix("")) + "_images", "is_dir": True}

        if is_batch:
            return {"path": str(first.parent), "is_dir": True}
        return {"path": str(first.with_suffix(f".{ext}")), "is_dir": False}

    # ------------------------------------------------------------- Conversions

    def _prepare_jobs(
        self,
        input_paths: list[str],
        output_target: str,
        ext: str,
        is_dir: bool,
        conflict_mode: str,
        *,
        media: bool = False,
    ) -> dict[str, Any]:
        """Common validation & conflict handling before conversion."""
        if not input_paths:
            return {"status": "error", "message": tr("Select an input file.")}

        if conflict_mode not in {"ask", "rename", "overwrite"}:
            return {"status": "error", "message": tr("Unknown conflict policy.")}

        inputs = []
        skipped = []
        for path in input_paths:
            if os.path.isfile(path):
                inputs.append(path)
            else:
                skipped.append({
                    "input_path": path,
                    "reason": "missing",
                    "message": tr("Input file is missing or unavailable: {path}").format(path=path),
                })

        target = output_target.strip()
        if not target:
            return {"status": "error", "message": tr("Specify where to save the result.")}

        # Keep the original operation's folder/file meaning after filtering inputs.
        if len(input_paths) == 1 and inputs:
            raw_jobs = [Job(inputs[0], target)]
        else:
            out_dir = Path(target)
            raw_jobs = [
                Job(p, str(out_dir / (f"{Path(p).stem}_images" if is_dir else f"{Path(p).stem}.{ext}")))
                for p in inputs
            ]

        safe, skipped_self, existing = conflicts.check_conflicts(
            raw_jobs, is_dir=is_dir, sources=input_paths, media=media,
        )
        skipped.extend({
            "input_path": j.input_path,
            "reason": "source",
            "message": tr("Skipped to protect a source file: {path}").format(path=j.input_path),
        } for j in raw_jobs if j not in safe)
        if not safe:
            return {
                "status": "error",
                "message": tr("No safe input files to process. Change the selection or output path."),
                "skipped": skipped,
            }

        if existing and conflict_mode == "ask":
            # Prompt frontend modal
            return {
                "status": "conflict",
                "existing_count": len(existing),
                "total_count": len(safe),
                "skipped_self": skipped_self,
                "first_conflict": existing[0].output_path,
                "skipped": skipped,
            }

        final_jobs = conflicts.apply_unique_names(
            safe, overwrite=conflict_mode == "overwrite", is_dir=is_dir, sources=input_paths, media=media,
        )

        return {
            "status": "ok",
            "jobs": final_jobs,
            "skipped_self": skipped_self,
            "skipped": skipped,
        }

    def start_markitdown(
        self,
        input_paths: list[str],
        output_target: str,
        extract_images: bool,
        conflict_mode: str = "ask",
    ) -> dict[str, Any]:
        """Start MarkItDown conversion batch."""
        with self._batch_lock:
            if self._closing.is_set():
                return {"status": "error", "message": tr("The application is closing.")}
            if self.get_installation_state()["active"]:
                return {"status": "error", "message": tr("Wait for the component installation to finish.")}
            if self._runner is not None and self._runner.is_alive():
                if self._runner.finishing.is_set():
                    self._runner.join()
                else:
                    return {"status": "busy", "batch": self._batch_state()}

            settings.put("markitdown/extract_images", extract_images)
            prep = self._prepare_jobs(input_paths, output_target, "md", False, conflict_mode, media=extract_images)
            if prep["status"] != "ok":
                return prep

            jobs: list[Job] = prep["jobs"]
            out_dir = Path(jobs[0].output_path).parent
            out_dir.mkdir(parents=True, exist_ok=True)

            self._last_result = jobs[0].output_path if len(jobs) == 1 else str(out_dir)
            self._last_tab = "markitdown"
            image_counts: list[int] = []

            def worker(job: Job, *, on_proc) -> None:
                c = convert_to_markdown(job.input_path, job.output_path, extract_images)
                image_counts.append(c)

            self._runner = BatchRunner(jobs, worker, max_workers=pool_size(len(jobs), heavy=False))
            self._wire_runner(self._runner, len(jobs), image_counts)
            self._runner.start()
            return {"status": "started", "total": len(jobs), "skipped": prep["skipped"]}

    def start_pandoc(
        self,
        input_paths: list[str],
        output_format: str,
        output_target: str,
        options: dict[str, Any],
        conflict_mode: str = "ask",
    ) -> dict[str, Any]:
        """Start Pandoc conversion batch."""
        with self._batch_lock:
            if self._closing.is_set():
                return {"status": "error", "message": tr("The application is closing.")}
            if self.get_installation_state()["active"]:
                return {"status": "error", "message": tr("Wait for the component installation to finish.")}
            if self._runner is not None and self._runner.is_alive():
                if self._runner.finishing.is_set():
                    self._runner.join()
                else:
                    return {"status": "busy", "batch": self._batch_state()}

            try:
                opts = PandocOptions(
                    format=output_format, toc=options.get("toc", False),
                    number_sections=options.get("number_sections", False),
                    highlight=options.get("highlight", ""),
                    pdf_engine=options.get("engine", "chromium"),
                    margin=options.get("margin", "2cm"),
                )
            except ValueError as error:
                return {"status": "error", "message": str(error)}

            prep = self._prepare_jobs(
                input_paths, output_target, output_format, False, conflict_mode,
                media=opts.extract_media,
            )
            if prep["status"] != "ok":
                return prep

            jobs: list[Job] = prep["jobs"]
            out_dir = Path(jobs[0].output_path).parent
            out_dir.mkdir(parents=True, exist_ok=True)

            self._last_result = jobs[0].output_path if len(jobs) == 1 else str(out_dir)
            self._last_tab = "pandoc"


            def say(msg: str) -> None:
                self.notify_js("onMessage", msg)

            def worker(job: Job, on_proc=None) -> None:
                pandoc.convert(
                    job.input_path,
                    job.output_path,
                    opts,
                    say if len(jobs) == 1 else (lambda _: None),
                    on_proc=on_proc,
                )

            self._runner = BatchRunner(jobs, worker, max_workers=pool_size(len(jobs), heavy=opts.is_heavy))
            self._wire_runner(self._runner, len(jobs), [])
            self._runner.start()
            return {"status": "started", "total": len(jobs), "skipped": prep["skipped"]}

    def start_images(
        self,
        input_paths: list[str],
        dest_folder: str,
        conflict_mode: str = "ask",
    ) -> dict[str, Any]:
        """Start image extraction batch."""
        with self._batch_lock:
            if self._closing.is_set():
                return {"status": "error", "message": tr("The application is closing.")}
            if self.get_installation_state()["active"]:
                return {"status": "error", "message": tr("Wait for the component installation to finish.")}
            if self._runner is not None and self._runner.is_alive():
                if self._runner.finishing.is_set():
                    self._runner.join()
                else:
                    return {"status": "busy", "batch": self._batch_state()}

            prep = self._prepare_jobs(input_paths, dest_folder, "", True, conflict_mode)
            if prep["status"] != "ok":
                return prep

            jobs: list[Job] = prep["jobs"]
            self._last_result = jobs[0].output_path if len(jobs) == 1 else str(Path(jobs[0].output_path).parent)
            self._last_tab = "images"
            counts: list[int] = []

            def worker(job: Job, *, on_proc) -> None:
                n = images.extract_images_only(job.input_path, job.output_path)
                counts.append(n)

            self._runner = BatchRunner(jobs, worker, max_workers=pool_size(len(jobs), heavy=False))
            self._wire_runner(self._runner, len(jobs), counts)
            self._runner.start()
            return {"status": "started", "total": len(jobs), "skipped": prep["skipped"]}

    def _wire_runner(self, runner: BatchRunner, total: int, metrics: list[int]) -> None:
        """Connect runner callbacks to frontend notifications."""
        tab, result_path = self._last_tab, self._last_result
        def on_prog(done: int, tot: int, name: str) -> None:
            self.notify_js("onProgress", {"done": done, "total": tot, "name": name})

        def on_msg(m: str) -> None:
            self.notify_js("onMessage", m)

        def on_comp(ok: int, failed: int) -> None:
            extra = {"extracted_images": sum(metrics) if metrics else 0}
            self.notify_js(
                "onCompleted",
                {
                    "ok": ok,
                    "failed": failed,
                    "result_path": result_path,
                    "tab": tab,
                    "cancelled": runner.cancel_requested,
                    "cancelled_count": runner.cancelled_count,
                    "extra": extra,
                },
            )

        runner.progress.connect(on_prog)
        runner.message.connect(on_msg)
        runner.completed.connect(on_comp)

    def get_batch_state(self) -> dict[str, Any]:
        with self._batch_lock:
            return self._batch_state()

    def _batch_state(self) -> dict[str, Any]:
        runner = self._runner
        active = runner is not None and runner.is_alive()
        return {
            "status": "closing" if self._closing.is_set() else (
                "cancelling" if active and runner.cancel_requested else "running" if active else "idle"
            ),
            "tab": self._last_tab if active else None,
        }

    def cancel_batch(self) -> dict[str, Any]:
        """Cancel running conversion batch."""
        with self._batch_lock:
            runner = self._runner
            if runner is not None and runner.is_alive():
                self.notify_js("onCancelling", {"tab": self._last_tab})
                self.notify_js("onMessage", tr("ℹ Cancelling — waiting for the files in progress..."))
                runner.cancel()
            return self._batch_state()

    def shutdown(self) -> None:
        """Keep the window/process alive until conversion workers and children finish."""
        self._closing.set()
        with self._batch_lock:
            runner = self._runner
        if runner is not None and runner.is_alive():
            self.cancel_batch()
            runner.join()
        with self._batch_lock:
            setup = self._setup_worker
        if setup is not None and setup.is_alive():
            setup.cancel()
            setup.join()
        # Let bounded component probes close their driver/browser/processes too.
        with self._components_lock:
            pass

    def on_closing(self) -> bool:
        if self._close_ready.is_set():
            return True
        if not self._closing.is_set():
            self._closing.set()

            def finish_close() -> None:
                self.shutdown()
                self._close_ready.set()
                if self._window is not None:
                    self._window.destroy()

            threading.Thread(target=finish_close, daemon=False).start()
        return False

    # ------------------------------------------------------------- Presets

    def save_preset(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        """Save user preset."""
        try:
            preset = presets.Preset.from_dict(data)
            presets.save(name, preset)
            settings.put("pandoc/last_preset", name.strip())
            return {"status": "ok", "name": name.strip()}
        except (ValueError, OSError) as e:
            return {"status": "error", "message": str(e)}

    def delete_preset(self, name: str) -> dict[str, Any]:
        """Delete user preset."""
        try:
            presets.delete(name)
            if settings.get_str("pandoc/last_preset") == name:
                settings.put("pandoc/last_preset", "")
            return {"status": "ok"}
        except (ValueError, OSError) as e:
            return {"status": "error", "message": str(e)}

    # ------------------------------------------------------- Components & Setup

    def check_components(self, refresh: bool = True) -> dict[str, Any]:
        """Return live status of optional and core components."""
        if refresh:
            with self._components_lock:
                if not self._closing.is_set() and not self.get_installation_state()["active"]:
                    self._components_state = components.check_components()
        result = dict(self._components_state or components.pending_status())
        result["installation"] = self.get_installation_state()
        result["install_options"] = install_options(result.get("details", {}))
        return result

    def get_installation_state(self) -> dict[str, Any]:
        worker = self._setup_worker
        return {**(worker.snapshot() if worker else {"status": "idle", "component": "", "message": "", "error": ""}),
                "active": worker is not None and worker.is_alive()}

    def install_component(self, component: str) -> dict[str, Any]:
        """Download only the component explicitly chosen in the UI."""
        if not isinstance(component, str):
            return {"status": "error", "message": tr("Unknown installable component.")}
        with self._batch_lock:
            if self._closing.is_set():
                return {"status": "error", "message": tr("The application is closing.")}
            if self.get_installation_state()["active"]:
                return {"status": "busy", "message": tr("Another component installation is running.")}
            if self._runner is not None and self._runner.is_alive():
                return {"status": "busy", "message": tr("Wait for the conversion to finish before installing components.")}
            with self._components_lock:
                if self._components_state is None:
                    return {"status": "error", "message": tr("Check the components before installing.")}
                option = install_options(self._components_state["details"]).get(component)
                if option is None or not option["available"]:
                    return {"status": "error", "message": tr(option["reason"] if option else "Unknown installable component.")}
                self._setup_worker = SetupWorker(component)
                self._setup_worker.start()
            return {"status": "started"}

    def cancel_component_install(self) -> dict[str, Any]:
        with self._batch_lock:
            worker = self._setup_worker
            if worker is not None and worker.is_alive():
                worker.cancel()
            return self.get_installation_state()

    # ------------------------------------------------- Windows Shell Integration

    def get_windows_integration(self) -> dict[str, Any]:
        if sys.platform != "win32":
            return {"context_menu": False, "sendto": False}
        return {
            "context_menu": any(wi.context_menu_installed(e) for e in wi.registered_extensions()),
            "sendto": wi.sendto_installed(),
            "can_remove_miktex": wi.can_remove_miktex(),
        }

    def prepare_removal(self, remove_data: bool = False, remove_miktex: bool = False) -> dict[str, Any]:
        from docforge.core.paths import is_frozen
        if type(remove_data) is not bool or type(remove_miktex) is not bool:
            return {"status": "error", "message": "Expected boolean cleanup options"}
        with self._batch_lock:
            if self._runner is not None and self._runner.is_alive():
                return {"status": "error", "message": tr("Wait for the conversion to finish before cleanup.")}
            if self._setup_worker is not None and self._setup_worker.is_alive():
                return {"status": "error", "message": tr("Wait for the component installation to finish.")}
            if is_frozen():
                try:
                    report = wi.prepare_cleanup(remove_data=remove_data, remove_miktex=remove_miktex, wait_for_exit=True)
                    return {"status": "preparing", "report": report}
                except (OSError, subprocess.SubprocessError) as error:
                    return {"status": "error", "message": str(error)}
        return self.set_windows_integration(False, False)

    def set_windows_integration(self, context_menu: bool, sendto: bool) -> dict[str, Any]:
        """Update Explorer context-menu and SendTo shortcuts."""
        if sys.platform != "win32":
            return {"status": "error", "message": "Windows only"}

        if type(context_menu) is not bool or type(sendto) is not bool:
            return {"status": "error", "message": "Expected boolean integration options"}
        try:
            if context_menu and any(wi.context_menu_state(e) == "foreign" for e in MENU_EXTS):
                raise FileExistsError("Context menu belongs to another copy of DocForge")
            if sendto and wi.sendto_state() == "foreign":
                raise FileExistsError("SendTo belongs to another copy of DocForge")
            if context_menu:
                wi.install_context_menu(MENU_EXTS)
            else:
                wi.uninstall_context_menu(MENU_EXTS)

            if sendto:
                wi.install_sendto()
            else:
                wi.uninstall_sendto()

            return {
                "status": "ok",
                "context_menu": any(wi.context_menu_installed(e) for e in MENU_EXTS),
                "sendto": wi.sendto_installed(),
            }
        except Exception as e:
            log.exception("Ошибка обновления интеграции с Windows: %s", e)
            return {"status": "error", "message": str(e)}

    # ----------------------------------------------------------------- Settings

    def remember_inputs(self, tab: str, paths: list[str]) -> list[list[str]]:
        if tab not in {"pandoc", "markitdown", "images"}:
            raise ValueError("Unknown tab")
        settings.push_recent(tab, paths)
        return settings.get_recent(tab)

    def save_pandoc_settings(self, data: dict[str, Any]) -> None:
        keys = {"format", "toc", "number_sections", "highlight", "engine", "margin", "last_preset"}
        settings.put_many({f"pandoc/{key}": value for key, value in data.items() if key in keys})

    def save_setting(self, key: str, value: Any) -> None:
        """Persist a setting key/value."""
        settings.put(key, value)

    def set_language(self, lang_code: str) -> dict[str, Any]:
        """Change application language."""
        if lang_code not in i18n.LANGUAGES:
            return {"status": "error"}

        settings.put("ui/language", lang_code)
        i18n.set_language(lang_code)
        if sys.platform == "win32":
            wi.update_context_menu_label(wi.registered_extensions())

        return {"status": "ok", "language": lang_code}

    # ----------------------------------------------------------- System Actions

    def open_path(self, target_path: str) -> dict[str, Any]:
        """Open file or folder in system file manager."""
        if not target_path:
            return {"status": "error", "message": tr("Select a result to open.")}
        p = Path(target_path)
        if not p.exists():
            return {"status": "error", "message": tr("The result no longer exists: {path}").format(path=p)}
        try:
            if sys.platform == "win32":
                os.startfile(str(p))
            elif sys.platform == "darwin":
                import subprocess
                subprocess.run(["open", str(p)], check=False)
            else:
                import subprocess
                subprocess.run(["xdg-open", str(p)], check=False)
        except OSError as e:
            log.warning("Не удалось открыть путь %s: %s", target_path, e)
            return {"status": "error", "message": str(e)}
        return {"status": "ok"}

    def open_log_folder(self) -> None:
        """Open directory containing docforge.log."""
        folder = user_data_dir() / "logs"
        self.open_path(str(folder))
