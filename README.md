# IntraSocial

A LAN-based internal social media and private messaging platform built with **FastAPI**, **Streamlit**, and **SQLite**.

## Key Features
- **Authentication & Sessions**: Registration, login, and logout backed by **Argon2id** password hashing and revocable server-side HMAC-SHA256 session tokens.
- **Profiles**: View team member profiles, activity metrics, and edit your full name, department, and bio.
- **Posts, Likes & Comments**: Create, edit, and delete posts (enforced by `@require_owner`), toggle likes, and post/remove comments.
- **Generator-Based Pagination**: Uses Python generators (`stream_feed_batches` and `iter_serialized_posts`) for memory-efficient paginated feed loading.
- **Encrypted Private Messaging**: Uses **X25519 + HKDF-SHA256 + AES-256-GCM**. Messages are encrypted before reaching the backend REST API and SQLite database.
  - *Security Note*: Because Streamlit executes Python on the host server per session, active session RAM on the Streamlit host handles plaintext during rendering while the FastAPI backend and SQLite database store only ciphertext.
- **Notifications & Search**: Real-time unread badges for likes, comments, and private messages, plus concurrent search across users and posts (`asyncio.gather`).
- **LAN & TLS Ready**: Self-signed LAN certificate generator (`scripts/generate_certs.py`) for HTTPS/TLS over Wi-Fi/LAN.

## Project Structure
- `backend/`: FastAPI app, OOP models (`User`, `Post`, `Comment`, `Message`, `Notification`), Argon2/E2EE security, decorators, generators, and REST routers.
- `frontend/`: Streamlit UI (`app.py`), `asyncio` `httpx` client (`api_client.py`), client-side E2EE (`crypto_client.py`), and modular views.
- `scripts/generate_certs.py`: Generates self-signed TLS certificates in `certs/` with detected LAN IPs.
- `tests/`: Unit and async integration tests.

## Quick Setup (Windows CMD)

1. **Install dependencies**
   ```cmd
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```

2. **Optional: Generate LAN HTTPS/TLS certificates**
   ```cmd
   python scripts\generate_certs.py
   ```

3. **Run the FastAPI backend (Terminal 1)**
   - HTTP (LAN):
     ```cmd
     uvicorn backend.main:app --host 0.0.0.0 --port 8000
     ```
   - HTTPS/TLS (LAN, after running `generate_certs.py`):
     ```cmd
     uvicorn backend.main:app --host 0.0.0.0 --port 8000 --ssl-keyfile certs\key.pem --ssl-certfile certs\cert.pem
     ```
     *(If using HTTPS on backend, set `FRONTEND_API_URL=https://127.0.0.1:8000` in `.env`.)*

4. **Run the Streamlit frontend (Terminal 2)**
   ```cmd
   streamlit run frontend/app.py --server.address 0.0.0.0 --server.port 8501
   ```

5. **Access from other devices on the same Wi-Fi/LAN**
   - Find your host machine's IPv4 address using `ipconfig`.
   - Open `http://<HOST_LAN_IP>:8501` in any browser on the same network (allow ports `8000` and `8501` in Windows Firewall if prompted).

## Running Tests
```cmd
pytest -v
```
