from enum import Enum


class FileStatus(Enum):
    UPLOAD_INITIATED = "upload_initiated"
    UPLOADED = "uploaded"
    HEADER_IDENTIFIED = "header_identified"
    SCHEMA_DETECTED = "schema_detected"
    DATA_PROFILING_COMPLETED = "data_profiling_completed"
    TRANSFORMATION_CONFIGURED = "transformation_configured"

    @classmethod
    def is_sql_recon_result_ready(cls, status: str | None) -> bool:
        """True when the file has at least completed schema detection.

        Used for re-running saved SQL reconciliation (`recon_result_tool`) and for
        gateway join-key scoring: sample data and configs exist for these states.
        """
        if not status:
            return False
        return status in (
            cls.SCHEMA_DETECTED.value,
            cls.DATA_PROFILING_COMPLETED.value,
            cls.TRANSFORMATION_CONFIGURED.value,
        )