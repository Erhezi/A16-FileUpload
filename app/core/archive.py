"""
Keeps an exact copy of every file a module loads, in the module's archive_path.
"""
import hashlib
import os


def archive_folder(path):
    """The archive folder as the OS wants it, repairing a UNC path read with extra backslashes."""
    if path.startswith('\\'):
        path = '\\\\' + path.lstrip('\\')
    return os.path.normpath(path)


def save_copy(folder, name, content):
    """
    Write the exact bytes to folder/name and return the path.

    Never replaces a file already there, and reads the copy back to check it matches,
    so a load only goes ahead with a good copy on the share.
    """
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, 'xb') as handle:
        handle.write(content)
    with open(path, 'rb') as handle:
        if hashlib.sha256(handle.read()).digest() != hashlib.sha256(content).digest():
            raise OSError('Archived copy does not match the upload.')
    return path
