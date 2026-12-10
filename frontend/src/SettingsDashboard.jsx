import React, { useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

export default function SettingsDashboard() {
  const [modes, setModes] = useState({});
  const [current, setCurrent] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    axios.get(`${API}/modes`).then((r) => setModes(r.data)).catch(() => setError('Could not load modes.'));
    axios.get(`${API}/config/mode`).then((r) => setCurrent(r.data.mode)).catch(() => {});
  }, []);

  const choose = async (mode) => {
    setError('');
    try {
      const response = await axios.post(`${API}/config/mode`, { mode });
      setCurrent(response.data.mode);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not switch mode.');
    }
  };

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">PREFERENCES</div>
          <h1>How this desk runs<span className="period-mark">.</span></h1>
          <p>Pick how much of the broker quota this platform is allowed to spend each day.</p>
        </div>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      <div className="mode-grid">
        {Object.entries(modes).map(([key, mode]) => (
          <button
            key={key}
            className={`market-card mode-card ${current === key ? 'mode-active' : ''}`}
            onClick={() => choose(key)}
          >
            <div className="eyebrow">{current === key ? 'ACTIVE' : 'AVAILABLE'}</div>
            <h2>{key}</h2>
            <div className="mode-cost">₹{mode.cost}<small>/day</small></div>
            <p className="chain-meta">{mode.api_calls} API calls</p>
            <ul className="scalp-reasons">
              {(mode.features || []).map((feature) => <li key={feature}>{feature}</li>)}
            </ul>
          </button>
        ))}
      </div>

      <section className="market-card chain-card">
        <div className="section-heading">
          <div><div className="eyebrow">CREDENTIALS</div><h2>Broker connection</h2></div>
        </div>
        <p className="setting-copy">
          Keys live in the backend <code>.env</code> file, never in the browser. Set
          {' '}<code>ZERODHA_API_KEY</code>, <code>ZERODHA_API_SECRET</code> and
          {' '}<code>ZERODHA_ACCESS_TOKEN</code>, then restart the API. Without a token the platform reads
          delayed public data and prices options from a model instead of the live chain.
        </p>
      </section>
    </main>
  );
}
