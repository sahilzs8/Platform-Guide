"""AWS SQS implementation of message queue interface."""

import os
import json
import asyncio
from typing import Callable, Awaitable, Dict, Any
import boto3
from botocore.exceptions import ClientError

from app.core.message_queue.base import MessageQueueInterface
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class SQSQueue(MessageQueueInterface):
    """Message queue implementation using AWS SQS.

    Uses SQS for production message queuing with high reliability.
    Maps stream_key to queue URLs via environment variables.
    """

    def __init__(self):
        """Initialize SQS client."""
        self.region = os.environ.get("AWS_REGION", "ap-south-1")

        self.sqs_client = boto3.client(
            "sqs",
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
            region_name=self.region,
        )

        # Map stream keys to SQS queue URLs
        self.queue_urls = {
            "governance:internal": os.environ.get("GOVERNANCE_INTERNAL_SQS_URL", ""),
            "governance:chat_service": os.environ.get("GOVERNANCE_CHAT_SERVICE_SQS_URL", ""),
        }

        logger.info(f"SQSQueue initialized in region {self.region}")

    def _get_queue_url(self, stream_key: str) -> str:
        """Get SQS queue URL for a stream key.

        Args:
            stream_key: Stream identifier

        Returns:
            Queue URL

        Raises:
            ValueError: If queue URL not configured
        """
        queue_url = self.queue_urls.get(stream_key)
        if not queue_url:
            raise ValueError(
                f"Queue URL not configured for stream '{stream_key}'. "
                f"Set environment variable for this stream."
            )
        return queue_url

    async def publish(self, stream_key: str, message: Dict[str, Any]) -> str:
        """Publish a message to an SQS queue.

        Args:
            stream_key: Stream identifier (mapped to queue URL)
            message: Message payload as dictionary

        Returns:
            Message ID assigned by SQS
        """
        try:
            queue_url = self._get_queue_url(stream_key)

            # Log what we're about to publish
            logger.info(
                f"[SQS] Publishing to {stream_key}: "
                f"user_id={message.get('user_id')}, "
                f"chat_id={message.get('chat_id')}, "
                f"message_id={message.get('message_id')}, "
                f"event={message.get('event')}, "
                f"message_type={message.get('message_type')}"
            )
            logger.debug(f"[SQS] Queue URL: {queue_url}")
            logger.debug(f"[SQS] Full message payload: {message}")

            # Serialize message to JSON
            message_body = json.dumps(message)
            logger.debug(f"[SQS] Serialized message size: {len(message_body)} bytes")

            # Build send_message parameters
            send_params = {
                "QueueUrl": queue_url,
                "MessageBody": message_body
            }

            # FIFO queue support: Add required attributes if queue is FIFO
            if queue_url.endswith('.fifo'):
                # MessageGroupId: Use user_id:chat_id for ordering messages per conversation
                user_id = message.get('user_id', 'default')
                chat_id = message.get('chat_id', 'default')
                send_params["MessageGroupId"] = f"{user_id}:{chat_id}"

                # MessageDeduplicationId: Use hash of message for deduplication
                # This prevents duplicate messages within 5-minute deduplication window
                import hashlib
                dedup_id = hashlib.sha256(message_body.encode()).hexdigest()[:128]
                send_params["MessageDeduplicationId"] = dedup_id

                logger.info(
                    f"[SQS] FIFO queue: MessageGroupId={send_params['MessageGroupId']}, "
                    f"DeduplicationId={dedup_id[:16]}..."
                )

            # Send message to SQS (run in thread pool to avoid blocking)
            response = await asyncio.to_thread(
                self.sqs_client.send_message,
                **send_params
            )

            message_id = response["MessageId"]
            logger.info(f"[SQS] ✓ Successfully published to {stream_key}: SQS MessageId={message_id}")
            return message_id

        except ClientError as e:
            logger.error(f"AWS error publishing to {stream_key}: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error publishing to {stream_key}: {e}", exc_info=True)
            raise

    async def subscribe(
        self,
        stream_key: str,
        consumer_group: str,
        callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Subscribe to an SQS queue and process messages.

        Continuously polls for messages and processes them via callback.
        Note: SQS doesn't have native consumer groups, but we can use
        the consumer_group parameter for logging/tracking.

        Args:
            stream_key: Stream identifier (mapped to queue URL)
            consumer_group: Consumer group name (for logging)
            callback: Async function to process each message
        """
        try:
            queue_url = self._get_queue_url(stream_key)

            logger.info(
                f"Starting to consume from {stream_key} "
                f"(consumer group: {consumer_group})"
            )

            # Process messages continuously
            while True:
                try:
                    # Receive messages from SQS
                    # (WaitTimeSeconds=5)
                    response = await asyncio.to_thread(
                        self.sqs_client.receive_message,
                        QueueUrl=queue_url,
                        MaxNumberOfMessages=10,
                        WaitTimeSeconds=5,  # Long polling
                        VisibilityTimeout=300  # 5 minutes to process
                    )

                    messages = response.get("Messages", [])

                    if not messages:
                        continue

                    # Process each message
                    for sqs_message in messages:
                        message_id = sqs_message["MessageId"]
                        receipt_handle = sqs_message["ReceiptHandle"]

                        try:
                            # Deserialize message
                            message_body = json.loads(sqs_message["Body"])

                            # Log received message
                            logger.info(
                                f"[SQS] Received from {stream_key}: "
                                f"SQS MessageId={message_id}, "
                                f"user_id={message_body.get('user_id')}, "
                                f"chat_id={message_body.get('chat_id')}, "
                                f"message_id={message_body.get('message_id')}"
                            )
                            logger.debug(f"[SQS] Message body: {message_body}")

                            # Kick off TaskIQ task (non-blocking, persisted, retryable)
                            from app.tasks.governance_tasks import process_governance_message_task

                            await process_governance_message_task.kiq(
                                message_body=message_body,
                                stream_key=stream_key,
                                consumer_group=consumer_group,
                                message_id=message_id,
                                receipt_handle=receipt_handle  # SQS needs this for ack
                            )

                            # Acknowledge immediately after queueing task
                            # Task will handle actual processing with lock
                            await self.acknowledge(stream_key, consumer_group, receipt_handle)

                            logger.debug(
                                f"[SQS] Queued TaskIQ task for message {message_id} "
                                f"(user={message_body.get('user_id')}, chat={message_body.get('chat_id')})"
                            )

                        except json.JSONDecodeError as e:
                            logger.error(f"[SQS] Invalid JSON in message {message_id}: {e}")
                        except Exception as e:
                            logger.error(
                                f"[SQS] Error queueing task for message {message_id}: {e}",
                                exc_info=True
                            )
                            # Don't delete failed messages - they'll become visible again
                            # after VisibilityTimeout and can be retried

                except asyncio.CancelledError:
                    logger.info(f"Consumer for {stream_key} cancelled")
                    break
                except Exception as e:
                    logger.error(f"Error in consumer loop: {e}", exc_info=True)
                    await asyncio.sleep(5)  # Back off on error

        except Exception as e:
            logger.error(f"Error subscribing to {stream_key}: {e}", exc_info=True)
            raise

    async def acknowledge(
        self,
        stream_key: str,
        consumer_group: str,
        message_id: str
    ) -> None:
        """Acknowledge successful processing of a message.

        Args:
            stream_key: Stream identifier (mapped to queue URL)
            consumer_group: Consumer group name (unused in SQS)
            message_id: Receipt handle from SQS (not the MessageId)
        """
        try:
            queue_url = self._get_queue_url(stream_key)

            # Delete message from queue (this is the SQS equivalent of ack)
            await asyncio.to_thread(
                self.sqs_client.delete_message,
                QueueUrl=queue_url,
                ReceiptHandle=message_id  # In SQS, we use receipt handle
            )

            logger.debug(f"Acknowledged message from {stream_key}")

        except ClientError as e:
            logger.error(f"AWS error acknowledging message: {e}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error acknowledging message: {e}", exc_info=True)
            raise

    async def close(self) -> None:
        """Close SQS client connection.

        Note: boto3 client doesn't require explicit closing, but
        we implement this for interface consistency.
        """
        logger.info("SQS client closed")
