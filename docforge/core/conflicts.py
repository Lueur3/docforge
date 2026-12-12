"""Conflict detection and name reservation for conversion jobs."""
import logging
import os
from dataclasses import replace
from pathlib import Path

from docforge.core.batch import Job
from docforge.core.paths import path_key, same_file, unique_path

log = logging.getLogger(__name__)


def output_paths(job: Job, *, is_dir: bool, media: bool) -> list[tuple[str, bool]]:
    """Include the converter's sidecar folder in overwrite protection."""
    paths = [(job.output_path, is_dir)]
    if media:
        paths.append((str(Path(job.output_path).with_suffix("")) + "_media", True))
    return paths


def is_occupied(path: str, is_dir: bool) -> bool:
    """True if the target is in the way (an existing empty folder is not)."""
    p = Path(path)
    if not os.path.lexists(p):
        return False
    if is_dir and p.is_dir():
        return any(p.iterdir())
    return True


def check_conflicts(
    jobs: list[Job], *, is_dir: bool = False, sources: list[str] | None = None,
    media: bool = False,
) -> tuple[list[Job], int, list[Job]]:
    """Inspect jobs for source clobbering, existing targets and batch collisions.

    Returns:
        (safe_jobs, skipped_self_count, existing_jobs)
    """
    safe: list[Job] = []
    skipped_self = 0
    protected = sources if sources is not None else [j.input_path for j in jobs]
    for job in jobs:
        targets = output_paths(job, is_dir=is_dir, media=media)
        if any(
            same_file(path, source)
            or (directory and Path(path_key(source)).is_relative_to(Path(path_key(path))))
            for path, directory in targets
            for source in protected
        ):
            skipped_self += 1
            log.warning("Пропуск: результат совпал бы с исходным файлом (%s)", job.input_path)
            continue
        safe.append(job)

    existing: list[Job] = []
    assigned: list[str] = []
    for job in safe:
        targets = output_paths(job, is_dir=is_dir, media=media)
        if any(is_occupied(path, directory) or any(same_file(path, p) for p in assigned)
               for path, directory in targets):
            existing.append(job)
        assigned.extend(path for path, _ in targets)
    return safe, skipped_self, existing


def apply_unique_names(
    jobs: list[Job], *, overwrite: bool = False, is_dir: bool = False,
    sources: list[str] | None = None,
    media: bool = False,
) -> list[Job]:
    """Reserve all original names before allocating alternatives.

    Overwrite permits existing results, never two jobs sharing one result.
    """
    taken = {path_key(path) for j in jobs for path, _ in output_paths(j, is_dir=is_dir, media=media)}
    taken.update(path_key(p) for p in (sources if sources is not None else [j.input_path for j in jobs]))
    renamed: list[Job] = []
    for job in jobs:
        target = Path(job.output_path)
        while True:
            targets = output_paths(replace(job, output_path=str(target)), is_dir=is_dir, media=media)
            assigned = [path for j in renamed for path, _ in output_paths(j, is_dir=is_dir, media=media)]
            collision = any(same_file(path, p) for path, _ in targets for p in assigned)
            occupied = any(is_occupied(path, directory) for path, directory in targets)
            # A file and a directory cannot replace each other with the converters.
            wrong_kind = any(Path(path).exists() and Path(path).is_dir() != directory
                             for path, directory in targets)
            allow_overwrite = overwrite and target == Path(job.output_path)
            if not (collision or wrong_kind or (occupied and not allow_overwrite)):
                break
            taken.add(path_key(target))
            target = unique_path(job.output_path, taken)
        taken.update(path_key(path) for path, _ in targets)
        renamed.append(replace(job, output_path=str(target)))
    return renamed
