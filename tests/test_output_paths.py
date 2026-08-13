from pathlib import Path

from ielts_short.pipeline import allocate_video_dir


def test_video_paths_are_fresh(tmp_path: Path):
    first = allocate_video_dir(tmp_path, "note", 1)
    first.mkdir(parents=True)
    second = allocate_video_dir(tmp_path, "note", 1)
    assert first != second
    assert first.parent == second.parent == tmp_path
