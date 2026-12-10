import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });

export default function OptionChain({ underlying = 'NIFTY' }) {
  const [chain, setChain] = useState(null);
  const [expiry, setExpiry] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await axios.get(`${API}/options/chain`, {
        params: { underlying, depth: 7, ...(expiry ? { expiry } : {}) },
      });
      setChain(response.data);
      if (!expiry && response.data.expiry) setExpiry(response.data.expiry);
    } catch (requestError) {
      setChain(null);
      setError(requestError.response?.data?.error || 'Could not load the option chain.');
    } finally {
      setLoading(false);
    }
  }, [underlying, expiry]);

  useEffect(() => { setExpiry(''); }, [underlying]);
  useEffect(() => { load(); }, [load]);

  return (
    <section className="market-card chain-card" id="option-chain">
      <div className="chain-heading">
        <div>
          <div className="eyebrow">OPTION CHAIN</div>
          <h2>{underlying}{chain ? <span className="chain-spot"> · spot {whole(chain.spot)}</span> : null}</h2>
        </div>
        <div className="chain-controls">
          {chain?.expiries?.length > 0 && (
            <select value={expiry} onChange={(event) => setExpiry(event.target.value)} aria-label="Expiry">
              {chain.expiries.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          )}
          {chain && (
            <span className="chain-meta">
              lot {chain.lot_size} · {chain.days_to_expiry}d to expiry · {chain.premium_source}
            </span>
          )}
        </div>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      {loading && !chain ? (
        <div className="chart-placeholder" style={{ minHeight: 160 }}>Building the strike ladder…</div>
      ) : chain ? (
        <div className="chain-scroll">
          <table className="chain-table">
            <thead>
              <tr>
                <th colSpan="4" className="chain-call-head">CALLS (CE)</th>
                <th className="chain-strike-head">STRIKE</th>
                <th colSpan="4" className="chain-put-head">PUTS (PE)</th>
              </tr>
              <tr className="chain-subhead">
                <th>Theta</th><th>Gamma</th><th>Delta</th><th>Premium</th>
                <th />
                <th>Premium</th><th>Delta</th><th>Gamma</th><th>Theta</th>
              </tr>
            </thead>
            <tbody>
              {chain.rows.map((row) => {
                const atm = row.strike === chain.atm_strike;
                return (
                  <tr key={row.strike} className={atm ? 'chain-atm' : ''}>
                    <td className="chain-dim">{row.call.theta}</td>
                    <td className="chain-dim">{row.call.gamma}</td>
                    <td>{row.call.delta}</td>
                    <td className="chain-premium chain-call">{rupees(row.call.premium)}</td>
                    <td className="chain-strike">{whole(row.strike)}{atm && <i>ATM</i>}</td>
                    <td className="chain-premium chain-put">{rupees(row.put.premium)}</td>
                    <td>{row.put.delta}</td>
                    <td className="chain-dim">{row.put.gamma}</td>
                    <td className="chain-dim">{row.put.theta}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {chain?.premium_source === 'Black-Scholes estimate' && (
        <p className="chain-footnote">
          Premiums are modelled, not traded prices. Connect a Kite access token to read the live chain.
        </p>
      )}
    </section>
  );
}
