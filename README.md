# dropzone-weather

A lightweight weather station receiver for the Skydive Midwest dropzone, running on adsbpi alongside the ADS-B receiver.

## Hardware

- **Station:** Ambient Weather WS-5000
- **Receiver host:** adsbpi (Raspberry Pi, `192.168.1.235`)

## How It Works

The WS-5000 console pushes data every 10 seconds using the AMBWeather protocol (GET request with sensor data as query params). The receiver captures these and stores them locally.

## API

| Endpoint | Description |
|---|---|
| `GET /api/weather` | Latest reading as JSON |
| `GET /api/windows` | Today's 30-min wind windows (sunrise–sunset) |
| `GET /` | Live dashboard (auto-refreshes every 15s) |
| `GET /data/report/` | Ingest endpoint (AMBWeather GET or Ecowitt POST) |

### Example

```bash
curl http://192.168.1.235:4000/api/weather
```

## Data Files

| File | Description |
|---|---|
| `latest.json` | Most recent reading |
| `history.jsonl` | All readings, one JSON object per line |
| `windows_YYYY-MM-DD.json` | 30-min wind windows for each day |

## 30-Minute Wind Windows

Tracks avg wind speed, max gust, and avg direction for each 30-minute slot from sunrise to sunset — replacing the manual whiteboard log.

## Setup

1. Copy `receiver.py` to the target host
2. Create the systemd service:

```ini
[Unit]
Description=Weather Station Data Receiver
After=network.target

[Service]
Type=simple
User=austingeorge
WorkingDirectory=/home/austingeorge/weather
ExecStart=/usr/bin/python3 /home/austingeorge/weather/receiver.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

3. Enable and start:

```bash
sudo systemctl enable --now weather-receiver
```

## Dropzone Coordinates

`lat=42.703821, lon=-87.958287` (used for sunrise/sunset calculations)
