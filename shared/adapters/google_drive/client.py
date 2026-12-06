"""Google Drive adapter wrapping ``shared.modules.upload_drive`` behind ``DriveUploadPort``."""

from __future__ import annotations

from shared.modules.upload_drive import authenticate_google_drive, upload_video_to_drive


class GoogleDriveUploadAdapter:
    """Implements ``DriveUploadPort`` via Google Drive API OAuth client."""

    def upload_video(
        self,
        local_path: str,
        *,
        folder_id: str | None = None,
        channel_id: str = "",
    ) -> str | None:
        if folder_id:
            return upload_video_to_drive(local_path, folder_id)
        return upload_video_to_drive(local_path)
