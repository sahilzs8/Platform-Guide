import requests
import mimetypes
import os
import sys
import argparse
import threading
import time

BASE_URL = "http://localhost:8000"  # Change to your API base
log_file = None

class Spinner:
    def __init__(self, message="Agent: Thinking & Processing"):
        self.message = message
        self.running = threading.Event()
        self.thread = None
    def start(self):
        self.running.set()
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()
    def _spin(self):
        dots = ""
        while self.running.is_set():
            print(f"\r{self.message}{dots}   ", end="", flush=True)
            dots += "."
            if len(dots) > 3:
                dots = ""
            time.sleep(0.7)
        # Clean up line
        print("\r" + " " * (len(self.message) + 6) + "\r", end="")
    def stop(self):
        self.running.clear()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1)  # prevent hanging forever

spinner = Spinner()

def get_headers(user_id, group_id, project_id=None):
    headers = {
        "X-User-Id": user_id,
        "User-Group-Level-Id": '500'
    }
    if project_id:
        headers["X-Project-Id"] = project_id
    return headers

def init_upload(user_id, group_id):
    group_name = group_id  # For simplicity, use group_id as name
    group_level_name = "500"  # Dummy level name
    filename = input("Enter file path: ")
    if log_file:
        log_file.write(filename + "\n")
        log_file.flush()
    if not os.path.isfile(filename):
        print("❌ File not found.")
        return

    file_basename = os.path.basename(filename)
    
    headers = get_headers(user_id, group_id)
    headers["X-Group-ID"] = group_id
    payload = {
        "group_name": group_name,
        "group_level_name": group_level_name,
        "filename": file_basename
    }

    response = requests.post(f"{BASE_URL}/api/v1/files/init-upload", json=payload, headers=headers)
    if response.status_code != 200:
        print("❌ Failed to initiate upload:", response.text)
        return

    result = response.json()
    file_id = result.get("file_id")
    upload_url = result.get("url") or result.get("presigned_url")
    fields = result.get("url_fields", {})

    if not file_id or not upload_url:
        print("❌ Invalid response from server during upload initiation.")
        return

    # Upload to S3 using POST with fields and file
    with open(filename, "rb") as f:
        # Guess content type
        content_type, _ = mimetypes.guess_type(filename)
        print(f"Guessed content type: {content_type}")
        if not content_type:
            content_type = "text/plain"  # fallback

        # Ensure it matches the policy (starts with text/)
        if not content_type.startswith("text/"):
            print(f"❌ Content-Type '{content_type}' rejected by S3 policy (must start with text/)")
            return

        files = {"file": (file_basename, f, content_type)}

        if "Content-Type" not in fields:
            fields["Content-Type"] = content_type

        upload_response = requests.post(upload_url, data=fields, files=files)
    
    if upload_response.status_code not in (200,201,204):
        print("❌ File upload to S3 failed:", upload_response.text, upload_response.status_code)
        return

    # Complete upload
    complete_payload = {"file_id": file_id}
    complete_headers = get_headers(user_id, group_id)
    complete_response = requests.post(f"{BASE_URL}/api/v1/files/complete-upload", json=complete_payload, headers=complete_headers)
    if complete_response.status_code != 200:
        print("❌ Failed to notify backend of completed upload:", complete_response.text)
        return

    data = complete_response.json().get("data", {})
    print(f"✅ Upload complete. File ID: {data.get('file_id')} Status: {data.get('status')}")

def aprint(msg):
    print(msg)
    if log_file:
        log_file.write(msg + "\n")
        log_file.flush()

def display_agent_response(agent_response):
    aprint("\nAgent:")

    result = agent_response.get("result", {})
    
    if message := result.get("message_to_user"):
        aprint(f"    {message}\n")

    if summary := result.get("task_summary"):
        aprint("  📄 Summary:")
        aprint(f"    {summary}\n")

    if breakdown := result.get("task_breakdown"):
        aprint("  📌 Task Breakdown:")
        for i, item in enumerate(breakdown, 1):
            aprint(f"    {i}. {item}")
            
    if questions := result.get("questions_to_user"):
        print("  ❓ Questions:")
        for i, q in enumerate(questions, 1):
            print(f"    {i}. {q}")



def is_input_piped():
    return not sys.stdin.isatty()

def handle_user_input(msg,user_id, group_id, project_id):
    if not msg:
        return
    if log_file:
        log_file.write(f"You: {msg}\n")
        log_file.flush()

    if msg.lower() == "upload":
        init_upload(user_id, group_id)
        return

    headers = get_headers(user_id, group_id, project_id)
    spinner.start()
    response = requests.post(f"{BASE_URL}/api/v1/etl/master-agent", headers=headers, json=msg)
    spinner.stop()
    if response.status_code != 200:
        print("❌ Error:", response.text)
        return

    data = response.json().get("data")
    display_agent_response(data)
    aprint("-" * 80)

def chat_loop(user_id, group_id, project_id):
    print("\n💬 Chat started. Type your message or 'Upload' to upload a file. Press Ctrl+C to exit.")
    if is_input_piped():
        print("📥 Detected piped input mode. Processing file content first.")
        try:
            for line in sys.stdin:
                file_input = line.strip()
                if not file_input:
                    continue
                print(f"You (piped): {file_input}")
                handle_user_input(file_input,user_id, group_id, project_id)
        except Exception as e:
            print("❌ Error reading piped input:", str(e))
            return
        
        try:
            sys.stdin = open('/dev/tty')
        except Exception as e:
            print("❌ Error restoring stdin:", str(e))
            return

    while True:
        try:
            msg = input("You: ").strip()
            handle_user_input(msg,user_id, group_id, project_id)

        except KeyboardInterrupt:
            spinner.stop()
            print("\n👋 Exiting. It's been a pleasure chatting with you!")
            break
        except Exception as e:
            print("❌ Unexpected error:", str(e))
            break



def main():
    parser = argparse.ArgumentParser(description="CLI chat tool with optional logging")
    parser.add_argument('--log-file', type=str, help='File to log chat interactions')
    args = parser.parse_args()

    global log_file
    if args.log_file:
        log_file = open(args.log_file, 'a', encoding='utf-8')
        print(f"📝 Logging chat to: {args.log_file}")

    print("🔧 Initialize Chat Tool")
    user_id = input("Enter X-User-Id: ").strip()
    group_id = "1"
    project_id = input("Enter X-Project-Id: ").strip()

    if not user_id or not group_id or not project_id:
        print("❌ All IDs are required.")
        sys.exit(1)

    chat_loop(user_id, group_id, project_id)

if __name__ == "__main__":
    main()
