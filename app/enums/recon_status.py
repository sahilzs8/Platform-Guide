from enum import Enum

class ReconStatus(Enum):
    RECON_PENDING = "recon_pending"
    RECON_INITIATED = "recon_intiated"
    RECON_INPROGRESS = "recon_inprogress" 
    RECON_FAILED = "recon_failed"
    RECON_COMPLETED = "recon_completed"
    RECON_ABORTED = "recon_aborted"