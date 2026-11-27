"""Exclusive publication of already validated staged files."""
from pathlib import Path
import os


# Publish new file.
def publish_new_file(stage, destination):
    # On Windows os.rename fails if the destination already exists. The stage
    # is under the target directory on the same volume, so publication remains
    # atomic without relying on NTFS hard-link privileges.
    if os.name == 'nt':
        if destination.parent.resolve() not in Path(stage).resolve().parents:
            raise ValueError('Publication must use a stage beneath the destination directory.')
        # Rename on os.
        os.rename(stage, destination)
    else:
        # Link on os.
        os.link(stage, destination)
