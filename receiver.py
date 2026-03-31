from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from datetime import datetime, timezone, timedelta, time
import json
import html
import math

DATA_DIR = Path('/home/austingeorge/weather')
LATEST_FILE = DATA_DIR / 'latest.json'
HISTORY_FILE = DATA_DIR / 'history.jsonl'
HOST = '0.0.0.0'
PORT = 4000
LATITUDE = 42.703821
LONGITUDE = -87.958287
WINDOW_MINUTES = 30

FIELD_LABELS = {
    'tempf': 'Temperature (°F)',
    'humidity': 'Humidity (%)',
    'windspeedmph': 'Wind Speed (mph)',
    'windgustmph': 'Wind Gust (mph)',
    'winddir': 'Wind Direction (°)',
    'rainin': 'Rain Rate (in)',
    'dailyrainin': 'Daily Rain (in)',
    'weeklyrainin': 'Weekly Rain (in)',
    'monthlyrainin': 'Monthly Rain (in)',
    'yearlyrainin': 'Yearly Rain (in)',
    'baromrelin': 'Relative Pressure (inHg)',
    'baromabsin': 'Absolute Pressure (inHg)',
    'uv': 'UV Index',
    'solarradiation': 'Solar Radiation (W/m²)',
    'dateutc': 'Station Timestamp (UTC)',
    'tempinf': 'Indoor Temperature (°F)',
    'humidityin': 'Indoor Humidity (%)',
    'received_at': 'Received At',
}

SUMMARY_FIELDS = [
    'tempf', 'humidity', 'windspeedmph', 'winddir', 'windgustmph',
    'rainin', 'dailyrainin', 'baromrelin', 'baromabsin', 'uv', 'solarradiation'
]

WIND_WINDOWS = []
ACTIVE_WINDOW = None
WINDOWS_DATE = None


def load_latest():
    if not LATEST_FILE.exists():
        return None
    try:
        with LATEST_FILE.open() as f:
            return json.load(f)
    except Exception:
        return None


def get_local_tzinfo():
    return datetime.now().astimezone().tzinfo


def get_windows_file(for_date):
    return DATA_DIR / f'windows_{for_date.isoformat()}.json'


def load_windows_for_date(for_date):
    global WIND_WINDOWS, WINDOWS_DATE, ACTIVE_WINDOW
    WINDOWS_DATE = for_date
    ACTIVE_WINDOW = None
    path = get_windows_file(for_date)
    if not path.exists():
        WIND_WINDOWS = []
        return
    try:
        with path.open() as f:
            data = json.load(f)
        WIND_WINDOWS = data if isinstance(data, list) else []
    except Exception:
        WIND_WINDOWS = []


def save_windows(for_date=None):
    if for_date is None:
        for_date = WINDOWS_DATE or datetime.now(get_local_tzinfo()).date()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = get_windows_file(for_date)
    with path.open('w') as f:
        json.dump(WIND_WINDOWS, f, indent=2)


def save_reading(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with LATEST_FILE.open('w') as f:
        json.dump(data, f, indent=2, sort_keys=True)
    with HISTORY_FILE.open('a') as f:
        f.write(json.dumps(data, sort_keys=True) + '\n')


def humanize_key(key):
    return FIELD_LABELS.get(key, key.replace('_', ' ').strip().title())


def render_value(value):
    if value is None or value == '':
        return '—'
    return html.escape(str(value))


def cardinal_direction(degrees):
    if degrees is None:
        return '—'
    directions = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
    idx = int((degrees % 360) / 22.5 + 0.5) % 16
    return directions[idx]


def render_wind_direction(value):
    try:
        degrees = float(value)
    except (TypeError, ValueError):
        return render_value(value)
    if degrees.is_integer():
        degrees_text = str(int(degrees))
    else:
        degrees_text = ('{:.1f}'.format(degrees)).rstrip('0').rstrip('.')
    return html.escape(f'{degrees_text}° {cardinal_direction(degrees)}')


def format_window_label(window_start, window_end):
    return f"{window_start.strftime('%H:%M')}–{window_end.strftime('%H:%M')}"


def render_windows_rows(windows):
    rows = []
    for idx, window in enumerate(sorted(windows, key=lambda item: item['window_start'], reverse=True)):
        start = datetime.fromisoformat(window['window_start'])
        end = datetime.fromisoformat(window['window_end'])
        rows.append(
            '''<tr id="window-row-{idx}">
<td data-field="time">{time_label}</td>
<td data-field="avg">{avg:.1f} mph</td>
<td data-field="gust">{gust:.1f} mph</td>
<td data-field="dir">{direction}</td>
</tr>'''.format(
                idx=idx,
                time_label=html.escape(format_window_label(start, end)),
                avg=float(window['avg_windspeed_mph']),
                gust=float(window['max_gust_mph']),
                direction=html.escape(cardinal_direction(float(window['avg_winddir']))),
            )
        )
    return ''.join(rows)


def render_windows_table(windows):
    if not windows:
        empty_state = '<p id="windows-empty">No completed daytime wind windows yet today.</p>'
        rows = ''
    else:
        empty_state = '<p id="windows-empty" hidden>No completed daytime wind windows yet today.</p>'
        rows = render_windows_rows(windows)

    return '''
    <section class="details wind-windows">
      <h2>Wind Windows</h2>
      {empty_state}
      <table id="wind-windows-table">
        <thead>
          <tr><th>Time</th><th>Avg Wind</th><th>Max Gust</th><th>Dir</th></tr>
        </thead>
        <tbody id="windows-body">{rows}</tbody>
      </table>
    </section>
    '''.format(empty_state=empty_state, rows=rows)


def render_dashboard(latest):
    windows = get_today_windows()
    if latest is None:
        body = '''
        <div class="empty" id="empty-state">
          <h1>Weather Receiver</h1>
          <p>No weather data received yet.</p>
        </div>
        {windows_table}
        '''.format(windows_table=render_windows_table(windows))
    else:
        summary_cards = []
        for key in SUMMARY_FIELDS:
            if key in latest:
                summary_value = render_wind_direction(latest.get(key)) if key == 'winddir' else render_value(latest.get(key))
                summary_cards.append('''
                <div class="card">
                  <div class="label">{label}</div>
                  <div class="value" id="val-{key}">{value}</div>
                </div>
                '''.format(key=html.escape(key), label=html.escape(humanize_key(key)), value=summary_value))

        details_rows = []
        for key in sorted(latest.keys()):
            value = render_wind_direction(latest.get(key)) if key == 'winddir' else render_value(latest.get(key))
            details_rows.append(
                '<tr><th>{}</th><td id="detail-{}">{}</td></tr>'.format(
                    html.escape(humanize_key(key)), html.escape(key), value
                )
            )

        body = '''
        <header>
          <h1>Weather Station Dashboard</h1>
          <p>Last received: <span id="detail-received-at-display">{received}</span></p>
          <p class="update-status" id="last-updated">updated just now</p>
        </header>
        <section class="grid">{cards}</section>
        {windows_table}
        <section class="details">
          <h2>All Fields</h2>
          <table><tbody>{rows}</tbody></table>
        </section>
        '''.format(
            received=render_value(latest.get('received_at')),
            cards=''.join(summary_cards),
            windows_table=render_windows_table(windows),
            rows=''.join(details_rows),
        )

    bootstrap_json = json.dumps(latest if latest is not None else {})
    return '''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Weather Station</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 0; padding: 2rem; background: #0f172a; color: #e2e8f0; }}
    header, .empty {{ margin-bottom: 1.5rem; }}
    h1, h2 {{ margin: 0 0 0.5rem; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 2rem; }}
    .card {{ background: #1e293b; border-radius: 14px; padding: 1rem; box-shadow: 0 6px 20px rgba(0,0,0,0.2); }}
    .label {{ font-size: 0.9rem; color: #94a3b8; margin-bottom: 0.5rem; }}
    .value {{ font-size: 1.5rem; font-weight: bold; }}
    .details {{ background: #1e293b; border-radius: 14px; padding: 1rem; overflow-x: auto; margin-bottom: 2rem; }}
    .update-status {{ margin-top: 0.35rem; color: #94a3b8; font-size: 0.95rem; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ text-align: left; padding: 0.75rem; border-bottom: 1px solid #334155; }}
    th {{ color: #93c5fd; width: 35%; }}
    thead th {{ width: auto; }}
    [hidden] {{ display: none !important; }}
  </style>
</head>
<body>
{body}
<script>
(() => {{
  const summaryFields = {summary_fields};
  let lastWeatherFetchAt = Date.now();
  let latestWeather = {bootstrap_json};

  function ordinal(day) {{
    if (day > 3 && day < 21) return 'th';
    switch (day % 10) {{
      case 1: return 'st';
      case 2: return 'nd';
      case 3: return 'rd';
      default: return 'th';
    }}
  }}

  function formatHumanDate(value) {{
    if (!value) return '—';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    const weekday = new Intl.DateTimeFormat(undefined, {{ weekday: 'long' }}).format(date);
    const month = new Intl.DateTimeFormat(undefined, {{ month: 'long' }}).format(date);
    const day = date.getDate();
    const time = new Intl.DateTimeFormat(undefined, {{ hour: 'numeric', minute: '2-digit' }}).format(date);
    return `${{weekday}}, ${{month}} ${{day}}${{ordinal(day)}} — ${{time}}`;
  }}

  function formatWindDirection(value) {{
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return value || '—';
    const directions = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
    const normalized = ((numeric % 360) + 360) % 360;
    const label = directions[Math.round(normalized / 22.5) % 16];
    const degreesText = Number.isInteger(numeric) ? String(numeric) : numeric.toFixed(1).replace(/\.0$/, '');
    return `${{degreesText}}° ${{label}}`;
  }}

  function setText(id, value) {{
    const el = document.getElementById(id);
    if (el) el.textContent = (value === null || value === undefined || value === '') ? '—' : value;
  }}

  function renderWeather(data) {{
    latestWeather = data || {{}};
    summaryFields.forEach((key) => {{
      let value = latestWeather[key];
      if (key === 'winddir') value = formatWindDirection(value);
      setText(`val-${{key}}`, value);
    }});

    Object.entries(latestWeather).forEach(([key, rawValue]) => {{
      let value = rawValue;
      if (key === 'received_at' || key === 'dateutc') value = formatHumanDate(rawValue);
      if (key === 'winddir') value = formatWindDirection(rawValue);
      setText(`detail-${{key}}`, value);
    }});

    setText('detail-received-at-display', formatHumanDate(latestWeather.received_at));
    lastWeatherFetchAt = Date.now();
  }}

  function renderWindows(windows) {{
    const tbody = document.getElementById('windows-body');
    const empty = document.getElementById('windows-empty');
    if (!tbody || !empty) return;

    const rows = Array.isArray(windows) ? windows : [];
    if (!rows.length) {{
      tbody.innerHTML = '';
      empty.hidden = false;
      return;
    }}

    empty.hidden = true;
    tbody.innerHTML = rows.map((window, index) => {{
      const start = new Date(window.window_start);
      const end = new Date(window.window_end);
      const timeLabel = Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())
        ? '—'
        : `${{String(start.getHours()).padStart(2, '0')}}:${{String(start.getMinutes()).padStart(2, '0')}}–${{String(end.getHours()).padStart(2, '0')}}:${{String(end.getMinutes()).padStart(2, '0')}}`;
      const avg = Number(window.avg_windspeed_mph);
      const gust = Number(window.max_gust_mph);
      const dirText = formatWindDirection(window.avg_winddir);
      const dir = typeof dirText === 'string' ? dirText.replace(/^([\d.]+°)\s+/, '') : '—';
      return `<tr id="window-row-${{index}}"><td data-field="time">${{timeLabel}}</td><td data-field="avg">${{Number.isFinite(avg) ? avg.toFixed(1) : '—'}} mph</td><td data-field="gust">${{Number.isFinite(gust) ? gust.toFixed(1) : '—'}} mph</td><td data-field="dir">${{dir}}</td></tr>`;
    }}).join('');
  }}

  async function fetchWeather() {{
    try {{
      const response = await fetch('/api/weather', {{ cache: 'no-store' }});
      if (!response.ok) return;
      const data = await response.json();
      renderWeather(data);
    }} catch (_err) {{
      // Keep current values on transient fetch errors.
    }}
  }}

  async function fetchWindows() {{
    try {{
      const response = await fetch('/api/windows', {{ cache: 'no-store' }});
      if (!response.ok) return;
      const data = await response.json();
      renderWindows(data);
    }} catch (_err) {{
      // Keep current values on transient fetch errors.
    }}
  }}

  function tickLastUpdated() {{
    const el = document.getElementById('last-updated');
    if (!el) return;
    const seconds = Math.max(0, Math.floor((Date.now() - lastWeatherFetchAt) / 1000));
    el.textContent = seconds <= 1 ? 'updated just now' : `updated ${{seconds}}s ago`;
  }}

  if (Object.keys(latestWeather).length) {{
    renderWeather(latestWeather);
  }}
  fetchWindows();
  tickLastUpdated();
  setInterval(tickLastUpdated, 1000);
  setInterval(fetchWeather, 10000);
  setInterval(fetchWindows, 60000);
}})();
</script>
</body>
</html>'''.format(
        body=body,
        summary_fields=json.dumps(SUMMARY_FIELDS),
        bootstrap_json=bootstrap_json,
    )


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def day_of_year(for_date):
    return for_date.timetuple().tm_yday


def normalize_degrees(value):
    return value % 360.0


def compute_sun_times(for_date, tzinfo):
    n = day_of_year(for_date)
    lng_hour = LONGITUDE / 15.0

    def calculate(is_sunrise):
        approx_time = n + ((6 - lng_hour) / 24.0) if is_sunrise else n + ((18 - lng_hour) / 24.0)
        mean_anomaly = (0.9856 * approx_time) - 3.289
        true_long = mean_anomaly + (1.916 * math.sin(math.radians(mean_anomaly))) + (0.020 * math.sin(math.radians(2 * mean_anomaly))) + 282.634
        true_long = normalize_degrees(true_long)

        right_ascension = math.degrees(math.atan(0.91764 * math.tan(math.radians(true_long))))
        right_ascension = normalize_degrees(right_ascension)

        l_quadrant = (math.floor(true_long / 90.0)) * 90.0
        ra_quadrant = (math.floor(right_ascension / 90.0)) * 90.0
        right_ascension = (right_ascension + (l_quadrant - ra_quadrant)) / 15.0

        sin_declination = 0.39782 * math.sin(math.radians(true_long))
        cos_declination = math.cos(math.asin(sin_declination))

        zenith = 90.833
        cos_hour = (
            math.cos(math.radians(zenith)) - (sin_declination * math.sin(math.radians(LATITUDE)))
        ) / (cos_declination * math.cos(math.radians(LATITUDE)))

        if cos_hour > 1:
            hour = 0.0
        elif cos_hour < -1:
            hour = 12.0
        else:
            hour_angle = 360.0 - math.degrees(math.acos(cos_hour)) if is_sunrise else math.degrees(math.acos(cos_hour))
            hour = hour_angle / 15.0

        local_mean_time = hour + right_ascension - (0.06571 * approx_time) - 6.622
        utc_hour = (local_mean_time - lng_hour) % 24.0

        utc_dt = datetime.combine(for_date, time(0, 0), tzinfo=timezone.utc) + timedelta(hours=utc_hour)
        return utc_dt.astimezone(tzinfo)

    sunrise = calculate(True)
    sunset = calculate(False)
    return sunrise, sunset


def get_window_bounds(dt_local):
    minute = 0 if dt_local.minute < WINDOW_MINUTES else WINDOW_MINUTES
    start = dt_local.replace(minute=minute, second=0, microsecond=0)
    end = start + timedelta(minutes=WINDOW_MINUTES)
    return start, end


def is_window_in_daylight(window_start, window_end):
    sunrise, sunset = compute_sun_times(window_start.date(), window_start.tzinfo)
    return window_start >= sunrise and window_end <= sunset


def ensure_window_state(for_date):
    global WINDOWS_DATE
    if WINDOWS_DATE != for_date:
        load_windows_for_date(for_date)


def upsert_window(window_data):
    for idx, existing in enumerate(WIND_WINDOWS):
        if existing.get('window_start') == window_data['window_start']:
            WIND_WINDOWS[idx] = window_data
            return
    WIND_WINDOWS.append(window_data)
    WIND_WINDOWS.sort(key=lambda item: item['window_start'])


def finalize_active_window():
    global ACTIVE_WINDOW
    if not ACTIVE_WINDOW or ACTIVE_WINDOW.get('reading_count', 0) == 0:
        ACTIVE_WINDOW = None
        return None

    avg_speed = ACTIVE_WINDOW['sum_windspeed'] / ACTIVE_WINDOW['reading_count']
    avg_dir = math.degrees(math.atan2(ACTIVE_WINDOW['sum_sin'], ACTIVE_WINDOW['sum_cos']))
    avg_dir = normalize_degrees(avg_dir)
    window_data = {
        'window_start': ACTIVE_WINDOW['window_start'].isoformat(),
        'window_end': ACTIVE_WINDOW['window_end'].isoformat(),
        'avg_windspeed_mph': round(avg_speed, 2),
        'max_gust_mph': round(ACTIVE_WINDOW['max_gust'], 2),
        'avg_winddir': round(avg_dir, 2),
        'reading_count': ACTIVE_WINDOW['reading_count'],
    }
    upsert_window(window_data)
    save_windows(ACTIVE_WINDOW['window_start'].date())
    ACTIVE_WINDOW = None
    return window_data


def process_wind_window(payload):
    global ACTIVE_WINDOW
    received_at = payload.get('received_at_local_dt')
    if received_at is None:
        return

    ensure_window_state(received_at.date())

    if ACTIVE_WINDOW and ACTIVE_WINDOW['window_start'].date() != received_at.date():
        finalize_active_window()

    window_start, window_end = get_window_bounds(received_at)
    if not is_window_in_daylight(window_start, window_end):
        if ACTIVE_WINDOW and ACTIVE_WINDOW['window_start'] != window_start:
            finalize_active_window()
        return

    windspeed = to_float(payload.get('windspeedmph'))
    windgust = to_float(payload.get('windgustmph'))
    winddir = to_float(payload.get('winddir'))

    if windspeed is None or windgust is None or winddir is None:
        if ACTIVE_WINDOW and ACTIVE_WINDOW['window_start'] != window_start:
            finalize_active_window()
        return

    if ACTIVE_WINDOW and ACTIVE_WINDOW['window_start'] != window_start:
        finalize_active_window()

    if ACTIVE_WINDOW is None:
        ACTIVE_WINDOW = {
            'window_start': window_start,
            'window_end': window_end,
            'sum_windspeed': 0.0,
            'max_gust': windgust,
            'sum_sin': 0.0,
            'sum_cos': 0.0,
            'reading_count': 0,
        }

    ACTIVE_WINDOW['sum_windspeed'] += windspeed
    ACTIVE_WINDOW['max_gust'] = max(ACTIVE_WINDOW['max_gust'], windgust)
    ACTIVE_WINDOW['sum_sin'] += math.sin(math.radians(winddir))
    ACTIVE_WINDOW['sum_cos'] += math.cos(math.radians(winddir))
    ACTIVE_WINDOW['reading_count'] += 1


def get_today_windows():
    tzinfo = get_local_tzinfo()
    today = datetime.now(tzinfo).date()
    ensure_window_state(today)
    return sorted(WIND_WINDOWS, key=lambda item: item['window_start'], reverse=True)


def ingest(params):
    tzinfo = get_local_tzinfo()
    now_local = datetime.now(tzinfo)
    payload = {k: v[-1] if isinstance(v, list) and v else '' for k, v in params.items()}
    payload['received_at'] = now_local.astimezone(timezone.utc).isoformat()
    payload['received_at_local'] = now_local.isoformat()
    payload['received_at_local_dt'] = now_local
    save_reading({k: v for k, v in payload.items() if k != 'received_at_local_dt'})
    process_wind_window(payload)
    payload.pop('received_at_local_dt', None)
    return payload


class WeatherHandler(BaseHTTPRequestHandler):
    def _send(self, status, body, content_type='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed_path = urlparse(self.path).path
        if parsed_path != '/data/report/':
            self._send(404, json.dumps({'error': 'not_found'}))
            return
        length = int(self.headers.get('Content-Length', '0'))
        raw = self.rfile.read(length).decode('utf-8', errors='replace')
        params = parse_qs(raw, keep_blank_values=True)
        payload = ingest(params)
        self._send(200, json.dumps({'status': 'ok', 'saved': True, 'fields': len(payload)}))

    def do_GET(self):
        if '/data/report/' in self.path:
            raw = self.path.split('/data/report/', 1)[-1].lstrip('?&')
            if raw:
                params = parse_qs(raw, keep_blank_values=True)
                payload = ingest(params)
                self._send(200, json.dumps({'status': 'ok', 'saved': True, 'fields': len(payload)}))
            else:
                self._send(200, json.dumps({'status': 'ok'}))
            return

        parsed = urlparse(self.path)
        path = parsed.path
        latest = load_latest()

        if path == '/data/report/':
            self._send(200, json.dumps({'status': 'ok'}))
        elif path == '/api/weather':
            if latest is None:
                self._send(404, json.dumps({'status': 'no_data'}))
            else:
                self._send(200, json.dumps(latest, indent=2, sort_keys=True))
        elif path == '/api/windows':
            self._send(200, json.dumps(get_today_windows(), indent=2))
        elif path == '/':
            self._send(200, render_dashboard(latest), 'text/html; charset=utf-8')
        else:
            self._send(404, json.dumps({'error': 'not_found'}))

    def log_message(self, fmt, *args):
        print('{} - {}'.format(self.address_string(), fmt % args))


if __name__ == '__main__':
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    load_windows_for_date(datetime.now(get_local_tzinfo()).date())
    server = ThreadingHTTPServer((HOST, PORT), WeatherHandler)
    print('Weather receiver listening on {}:{}'.format(HOST, PORT))
    server.serve_forever()
