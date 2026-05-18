import time
from app.core.celery_app import celery_app


@celery_app.task
def process_data_background(data: dict, processing_time: int = 2):
    """
    Simple background task that processes some data
    Args:
        data: Dictionary containing data to process
        processing_time: How long to simulate processing (seconds)
    """
    print(f"Started processing data: {data}")
    
    # Simulate some work
    time.sleep(processing_time)
    
    # Return result
    result = {
        "status": "completed",
        "processed_items": len(data.get("items", [])),
        "processing_time": processing_time,
        "message": f"Successfully processed {len(data.get('items', []))} items"
    }
    
    print(f"Finished processing: {result}")
    return result 