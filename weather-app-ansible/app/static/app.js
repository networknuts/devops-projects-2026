const $ = (id) => document.getElementById(id);
const form = $('weather-form');
let current = null;
const sun = '<circle cx="78" cy="62" r="28"/><path d="M78 12v10m0 80v10M28 62H18m120 0h-10M43 27l7 7m56 56 7 7m0-70-7 7M50 90l-7 7"/>';
const cloud = '<path d="M39 107a23 23 0 0 1 0-46 32 32 0 0 1 62-6 26 26 0 1 1 7 52Z"/>';
const partly = '<path d="M47 71A27 27 0 1 1 88 39M63 4v11M15 49H4m24-32-8-8m7 74-9 9m80-76-8 8"/><path d="M61 117a23 23 0 0 1 0-46h8a31 31 0 0 1 60-3 24.5 24.5 0 1 1 1 49Z"/>';
function icon(id, day) {
  if (id === 800) return day ? sun : '<path d="M105 98A46 46 0 0 1 61 21a43 43 0 1 0 44 77Z"/>';
  if (id === 801 || id === 802) return partly;
  if (id >= 803) return cloud;
  if (id >= 700) return '<path d="M25 40h110M15 62h115M30 84h115M20 106h100"/>';
  if (id >= 600) return '<g transform="translate(0 -16)">' + cloud + '</g><path d="M40 111v8m-4-4h8m30-4v8m-4-4h8m30-4v8m-4-4h8"/>';
  if (id < 300) return '<g transform="translate(0 -20)">' + cloud + '</g><path d="m76 87-13 20h20l-12 20"/>';
  return '<g transform="translate(0 -20)">' + cloud + '</g><path d="m45 101-6 14m35-14-6 14m35-14-6 14"/>';
}
function updateFreshness() {
  if (!current) return;
  const age = Math.max(0, Math.floor((Date.now() / 1000 - current.fetched_at) / 60));
  const remaining = Math.max(0, Math.ceil((current.expires_at - Date.now() / 1000) / 60));
  const ageText = age < 1 ? 'just now' : age < 60 ? `${age} min ago` : `${Math.floor(age / 60)}h ${age % 60}m ago`;
  const timeText = remaining >= 60 ? `${Math.floor(remaining / 60)}h ${remaining % 60}m` : `${remaining} min`;
  $('updated').textContent = remaining ? `Fetched ${ageText} · Refreshes in ${timeText}` : 'This result has expired. Search again for an update.';
  $('updated').title = `Provider observation: ${new Date(current.observed_at * 1000).toLocaleString()}`;
}
function render(data) {
  current = data;
  $('place').textContent = `${data.place}, ${data.country}`;
  $('postcode').textContent = data.postal_code;
  $('temperature').textContent = Math.round(data.temperature);
  $('description').textContent = data.description;
  $('feels').textContent = `${Math.round(data.feels_like)}°C`;
  $('humidity').textContent = `${Math.round(data.humidity)}%`;
  $('wind').textContent = `${Math.round(data.wind_kmh)} km/h`;
  $('visibility').textContent = data.visibility_km === null ? '—' : `${data.visibility_km} km`;
  $('icon-content').innerHTML = icon(data.condition_id, data.is_day);
  $('weather-icon').setAttribute('aria-label', data.description);
  $('source').textContent = data.source === 'cache' ? 'Saved weather · Powered by OpenWeather' : 'Fresh from OpenWeather';
  $('empty').hidden = true;
  $('result').hidden = false;
  $('freshness').hidden = false;
  updateFreshness();
}
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  $('search').disabled = true;
  $('search').querySelector('span').textContent = 'Finding weather…';
  $('status').className = 'status';
  $('status').textContent = 'Checking the weather for your location…';
  $('result').hidden = true;
  $('freshness').hidden = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 40000);
  try {
    const query = new URLSearchParams(new FormData(form));
    const response = await fetch(`/api/weather?${query}`, {signal: controller.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Weather is temporarily unavailable. Please try again.');
    render(data);
    $('status').textContent = '';
  } catch (error) {
    $('empty').hidden = false;
    $('status').className = 'status error';
    $('status').textContent = error.name === 'AbortError' ? 'The request took too long. Please try again.' : error instanceof TypeError || error instanceof SyntaxError ? 'Unable to reach the weather service. Please try again.' : error.message;
  } finally {
    clearTimeout(timeout);
    $('search').disabled = false;
    $('search').querySelector('span').textContent = 'Find weather';
  }
});
fetch('/api/countries').then(r => {if (!r.ok) throw new Error(); return r.json();}).then(countries => {
  const selected = $('country').value;
  $('country').replaceChildren(...countries.map(c => new Option(c.name, c.code)));
  $('country').value = selected;
}).catch(() => { /* Keep the initial country choices available when offline. */ });
setInterval(updateFreshness, 30000);
