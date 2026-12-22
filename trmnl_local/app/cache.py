"""The latest rendered PNGs, per view; the previous one stays downloadable."""

import hashlib

_KEEP_PER_VIEW = 2


def filename_for(png: bytes) -> str:
    return hashlib.sha256(png).hexdigest()[:16] + ".png"


class ViewCache:
    def __init__(self) -> None:
        self._views: dict[str, list[str]] = {}  # view -> filenames, newest last
        self._images: dict[str, bytes] = {}

    def put(self, view: str, png: bytes) -> str:
        filename = filename_for(png)
        names = self._views.setdefault(view, [])
        if names and names[-1] == filename:
            return filename
        if filename in names:
            names.remove(filename)
        names.append(filename)
        self._images[filename] = png
        while len(names) > _KEEP_PER_VIEW:
            self._drop(names.pop(0))
        return filename

    def latest(self, view: str) -> tuple[str, bytes] | None:
        names = self._views.get(view)
        if not names:
            return None
        return names[-1], self._images[names[-1]]

    def by_filename(self, filename: str) -> bytes | None:
        return self._images.get(filename)

    def _drop(self, filename: str) -> None:
        if not any(filename in names for names in self._views.values()):
            self._images.pop(filename, None)
