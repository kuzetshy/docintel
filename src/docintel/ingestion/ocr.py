"""Text recognition (OCR) with the Tesseract command-line program."""

import io
import subprocess

from PIL.Image import Image

from docintel.ingestion.errors import OcrError

DPI = 300  # the resolution Tesseract works best at
_LANGUAGE = "eng"  # the embedding model is English-only as well
_TIMEOUT_S = 60


def recognize(image: Image) -> list[str]:
    """Return the non-empty text lines found in an image rendered at `DPI`."""
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", _LANGUAGE, "--dpi", str(DPI)],
            input=buffer.getvalue(),
            capture_output=True,
            check=True,
            timeout=_TIMEOUT_S,
        )
    except FileNotFoundError as exc:
        raise OcrError("needs OCR, but Tesseract is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise OcrError(f"OCR took longer than {_TIMEOUT_S} s on one page") from exc
    except subprocess.CalledProcessError as exc:
        details = exc.stderr.decode("utf-8", errors="replace").strip()
        raise OcrError(f"OCR failed: {details}") from exc
    lines = result.stdout.decode("utf-8", errors="replace").splitlines()
    return [line.strip() for line in lines if line.strip()]
