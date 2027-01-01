"""Safe storage of resolution evidence files."""
import os
import uuid

from services.workflow import WorkflowError

# extension -> accepted file signatures
SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "pdf": (b"%PDF-",),
}


def save_evidence(file_storage, upload_folder):
    """Validate and save an uploaded file under a random name; return that name."""
    original = file_storage.filename or ""
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in SIGNATURES:
        raise WorkflowError("Evidence must be a PNG, JPG or PDF file.")

    header = file_storage.stream.read(8)
    file_storage.stream.seek(0)
    if not any(header.startswith(sig) for sig in SIGNATURES[ext]):
        raise WorkflowError("The uploaded file's content does not match its file type.")

    filename = f"{uuid.uuid4().hex}.{ext}"
    os.makedirs(upload_folder, exist_ok=True)
    file_storage.save(os.path.join(upload_folder, filename))
    return filename
