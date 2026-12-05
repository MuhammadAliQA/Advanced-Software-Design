# Hotel Booking

PostgreSQL-backed hotel booking service demonstrating reservation consistency, idempotent requests, read-your-writes routing, and a recoverable booking saga with a transactional outbox.

## Requirements

- Python 3.12 or later
- Docker Desktop with Docker Compose

## Run locally

Install the Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Start the databases, replica, cache, and durable message broker:

```powershell
docker compose up -d --wait
```

Start the API:

```powershell
python main.py
```

The API documentation is available at <http://localhost:5080/docs>. By default, the hotel database uses port 5432, payments uses 5434, the Redis cache uses 6379, and the message broker uses 6380. If a port is already in use, set `HOTEL_DB_PORT` or `HOTEL_PAYMENTS_PORT` before starting Compose, and set the same values in the shell that runs `main.py`.

To stop the services without deleting their persisted data:

```powershell
docker compose down
```

## Tests

Run the unit and API tests:

```powershell
python -m pytest -q
```

The seven Docker-backed P12c integration tests are opt-in. Run them with the services above running:

```powershell
$env:HOTEL_P12C_TESTS = "1"
python -m pytest -q test_p12c_integration.py
Remove-Item Env:HOTEL_P12C_TESTS
```

Check module boundaries with:

```powershell
lint-imports
```

`uv.lock` is the uv lockfile for reproducible dependency resolution; `requirements.txt` is provided for standard pip installations.
