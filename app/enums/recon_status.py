from enum import Enum


class ReconStatus(str, Enum):
    RECON_PENDING = "recon_pending"
    RECON_INITIATED = "recon_initiated"
    RECON_INPROGRESS = "recon_inprogress"
    RECON_COMPLETED = "recon_completed"
    RECON_FAILED = "recon_failed"
