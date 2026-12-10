import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import MarketChart from './MarketChart';

const API = 'http://localhost:5001/api';
const INDEX_LABELS = { NIFTY: 'NIFTY 50', BANKNIFTY: 'BANK NIFTY', FINNIFTY: 'FIN NIFTY', MIDCPNIFTY: 'MIDCAP SELECT', SENSEX: 'SENSEX' };
const FALLBACK_INDICES = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'SENSEX'];
const FALLBACK_STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFCBANK', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO'];

const currency = (value) => Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const todayLabel = new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: '2-digit', month: 'long' }).format(new Date()).toUpperCase();

function ErrorNote({ children }) {
  return children ? <div role="alert" className="error-note">{children}</div> : null;
}

function IndexTile({ item, onClick, active }) {
  if (item.error) return <button className={`index-tile ${active ? 'index-active' : ''}`} onClick={onClick}><span>{item.name}</span><small>Feed unavailable</small></button>;
  const positive = item.change_percent >= 0;
  return <button className={`index-tile ${active ? 'index-active' : ''}`} onClick={onClick}>
    <span className="index-name">{item.name}</span>
    <strong>{currency(item.price)}</strong>
    <span className={positive ? 'positive' : 'negative'}>{positive ? '↗' : '↘'} {positive ? '+' : ''}{item.change_percent}%</span>
  </button>;
}

// The API answers BUY / SELL / HOLD. On a daily chart that is a state which
// holds for weeks, and it has been measured as unprofitable, so it is shown
// as the reading it is rather than as an instruction.
const READING = { BUY: 'MACD ABOVE SIGNAL', SELL: 'MACD BELOW SIGNAL', HOLD: 'NO CLEAR READING' };

export default function Dashboard({ chartTarget }) {
  const [universe, setUniverse] = useState({ indices: FALLBACK_INDICES, stocks: FALLBACK_STOCKS });
  const [selectedStock, setSelectedStock] = useState('SBIN');
  const [chartSymbol, setChartSymbol] = useState('NIFTY');
  const [range, setRange] = useState('1D');
  const [interval, setCandleInterval] = useState('1m');
  const [chart, setChart] = useState(null);
  const [quote, setQuote] = useState(null);
  const [quoteError, setQuoteError] = useState('');
  const [indices, setIndices] = useState([]);
  const [signal, setSignal] = useState(null);
  const [options, setOptions] = useState(null);
  const [chartLoading, setChartLoading] = useState(true);
  const [signalLoading, setSignalLoading] = useState(true);
  const [signalError, setSignalError] = useState('');
  const [optionsError, setOptionsError] = useState('');
  const [chartError, setChartError] = useState('');

  const loadMarket = useCallback(async () => {
    setChartLoading(true);
    setChartError('');
    try {
      const response = await axios.get(`${API}/chart`, { params: { symbol: chartSymbol, range, interval } });
      setChart(response.data);
    } catch (error) {
      setChart(null);
      setChartError(error.response?.data?.error || 'Could not load chart data. Check the backend connection.');
    } finally {
      setChartLoading(false);
    }
  }, [chartSymbol, range, interval]);

  const loadSignals = useCallback(async () => {
    setSignalLoading(true);
    setSignalError('');
    setOptionsError('');
    const [signalResult, optionsResult] = await Promise.allSettled([
      axios.post(`${API}/signals`, { symbol: selectedStock }),
      axios.post(`${API}/options-suggestions`, { symbol: selectedStock }),
    ]);
    if (signalResult.status === 'fulfilled') setSignal(signalResult.value.data);
    else {
      setSignal(null);
      setSignalError(signalResult.reason.response?.data?.error || 'Could not fetch the stock signal.');
    }
    if (optionsResult.status === 'fulfilled') setOptions(optionsResult.value.data);
    else {
      setOptions(null);
      setOptionsError(optionsResult.reason.response?.data?.error || 'Could not load option contracts.');
    }
    setSignalLoading(false);
  }, [selectedStock]);

  const loadQuote = useCallback(async () => {
    setQuoteError('');
    try {
      const response = await axios.get(`${API}/quote`, { params: { symbol: chartSymbol } });
      setQuote(response.data);
    } catch (error) {
      setQuote(null);
      setQuoteError(error.response?.data?.error || 'Quote request failed.');
    }
  }, [chartSymbol]);

  useEffect(() => { loadMarket(); }, [loadMarket]);
  useEffect(() => { loadSignals(); }, [loadSignals]);
  useEffect(() => {
    loadQuote();
    const timer = window.setInterval(loadQuote, 30000);
    return () => window.clearInterval(timer);
  }, [loadQuote]);
  useEffect(() => {
    if (chartTarget?.symbol) setChartSymbol(chartTarget.symbol);
  }, [chartTarget]);
  useEffect(() => {
    axios.get(`${API}/options/universe`)
      .then((response) => setUniverse({
        indices: response.data.indices?.length ? response.data.indices : FALLBACK_INDICES,
        stocks: response.data.stocks?.length ? response.data.stocks : FALLBACK_STOCKS,
      }))
      .catch(() => {});
  }, []);
  useEffect(() => {
    const loadIndices = () => axios.get(`${API}/indices`).then((response) => setIndices(response.data.indices || [])).catch(() => setIndices([]));
    loadIndices();
    const timer = window.setInterval(loadIndices, 30000);
    return () => window.clearInterval(timer);
  }, []);

  const chooseIndex = (symbol) => setChartSymbol(symbol);
  const changeRange = (nextRange) => {
    setRange(nextRange);
    if (nextRange === '1W') setCandleInterval('15m');
    else if (nextRange === '1M' || nextRange === '3M') setCandleInterval('1d');
    else if (interval === '1d') setCandleInterval('1m');
  };
  const changeInterval = (nextInterval) => {
    setCandleInterval(nextInterval);
    setRange('1D');
  };
  const selectedChartLabel = INDEX_LABELS[chartSymbol] || chartSymbol;
  const STOCKS = universe.stocks;

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">{todayLabel} <span className="session-tag">INDIA MARKETS</span></div>
          <h1>Market room<span className="period-mark">.</span></h1>
          <p>One clear view of the tape, your watchlist, and what the setup is saying.</p>
        </div>
        <button className="refresh-button" onClick={() => { loadMarket(); loadSignals(); loadQuote(); }}><span>↻</span> Refresh market</button>
      </div>

      <div className="index-ribbon">
        {indices.length ? indices.map((item) => <IndexTile key={item.symbol} item={item} active={chartSymbol === item.symbol} onClick={() => chooseIndex(item.symbol)} />) : (
          <><IndexTile item={{ name: 'NIFTY 50', symbol: 'NIFTY' }} active={chartSymbol === 'NIFTY'} onClick={() => chooseIndex('NIFTY')} /><IndexTile item={{ name: 'SENSEX', symbol: 'SENSEX' }} active={chartSymbol === 'SENSEX'} onClick={() => chooseIndex('SENSEX')} /></>
        )}
        <div className="market-open"><span className="live-dot" /> Kite market feed</div>
      </div>

      <div className="trading-grid">
        <div className="primary-column">
          <div className="chart-toolbar">
            <label htmlFor="chart-symbol">CHARTING</label>
            <select id="chart-symbol" value={chartSymbol} onChange={(event) => setChartSymbol(event.target.value)}>
              <optgroup label="Indices">{universe.indices.map((symbol) => <option key={symbol} value={symbol}>{INDEX_LABELS[symbol] || symbol}</option>)}</optgroup>
              <optgroup label={`F&O stocks (${STOCKS.length})`}>{STOCKS.map((symbol) => <option key={symbol} value={symbol}>{symbol}</option>)}</optgroup>
            </select>
            <span className="toolbar-spacer" />
            <span className="chart-instrument">{selectedChartLabel}</span>
          </div>
          <ErrorNote>{chartError}</ErrorNote>
          <MarketChart bars={chart?.bars} loading={chartLoading} symbol={selectedChartLabel} range={range} interval={interval} onRangeChange={changeRange} onIntervalChange={changeInterval} quote={quote} quoteError={quoteError} />
          {chart && <div className="chart-footnote">Source: {chart.data_source} <span>·</span> Updated {new Date(chart.as_of).toLocaleString()}</div>}
          <section className="market-card signal-card">
            <div className="section-heading">
              <div><div className="eyebrow">DAILY INDICATOR</div><h2>MACD and RSI reading</h2></div>
              <select aria-label="Select stock for signal" value={selectedStock} onChange={(event) => setSelectedStock(event.target.value)}>
                {STOCKS.map((symbol) => <option value={symbol} key={symbol}>{symbol}</option>)}
              </select>
            </div>
            <ErrorNote>{signalError}</ErrorNote>
            {signalLoading ? <div className="inline-loading">Reading price history…</div> : signal && <>
              <div className="signal-summary">
                <div><span className="small-label">LAST TRADED</span><strong>₹{currency(signal.price)}</strong><small className={signal.change_percent >= 0 ? 'positive' : 'negative'}>{signal.change_percent >= 0 ? '+' : ''}{signal.change_percent}% session change</small></div>
                <span className="signal-pill reading">{READING[signal.signal] || signal.signal}</span>
                <div className="signal-stat"><span className="small-label">RSI 14</span><strong>{signal.rsi}</strong></div>
                <div className="signal-stat"><span className="small-label">MACD</span><strong>{signal.macd}</strong></div>
              </div>
              <p className="signal-caption">Daily 12/26/9 MACD against its signal line, with 14-period RSI · daily change vs previous close · {signal.data_source} · as of {new Date(signal.as_of).toLocaleString()}</p>
              <p className="signal-untested">Where the daily MACD sits, not a trade call. Tested on NIFTY 5-minute data over 196 sessions: the crossover returned −1.46 points at 60 minutes against a cost hurdle of 18.25, with a hit rate under 50%. Nothing here is sized, costed or routed to the broker.</p>
            </>}
          </section>
        </div>

        <aside className="secondary-column">
          <section className="watch-card" id="fo-watchlist">
            <div className="watch-heading"><div><div className="eyebrow">YOUR LIST</div><h2>F&O watchlist</h2></div><span className="watch-count">{STOCKS.length} SCRIPTS</span></div>
            <div className="watch-list">
              {STOCKS.map((symbol) => <button key={symbol} className={selectedStock === symbol ? 'watch-row watch-selected' : 'watch-row'} onClick={() => { setSelectedStock(symbol); setChartSymbol(symbol); }}>
                <span className="watch-symbol">{symbol.slice(0, 2)}</span><span className="watch-name">{symbol}<small>NSE · F&O</small></span><span className="watch-arrow">↗</span>
              </button>)}
            </div>
          </section>

          <section className="options-card" id="option-ideas">
            <div className="options-heading"><div><div className="eyebrow">DERIVATIVES DESK</div><h2>Option idea</h2></div><span className="options-star">✳</span></div>
            <div className="option-for">FOR <b>{selectedStock}</b></div>
            <ErrorNote>{optionsError}</ErrorNote>
            {options ? <>
              <div className="option-bias">
                <span>{options.underlying_signal === 'HOLD' ? 'WAIT FOR SETUP' : `${options.underlying_signal} BIAS`}</span>
                <small>{options.expiry} expiry · ATM ₹{currency(options.atm_strike)}</small>
              </div>
              <div className="option-pair">
                {['call', 'put'].map((side) => {
                  const quote = options.options?.[side];
                  const isSuggested = options.suggested_type === (side === 'call' ? 'CE' : 'PE');
                  return <div key={side} className={`option-quote ${isSuggested ? 'option-highlight' : ''}`}>
                    <span className="option-type">{side === 'call' ? 'CALL' : 'PUT'} {isSuggested && <i>IDEA</i>}</span>
                    {quote ? <><strong>₹{currency(quote.last_price)}</strong><small>{quote.tradingsymbol}</small><small>{quote.lot_size} units / lot</small></> : <small>Unavailable</small>}
                  </div>;
                })}
              </div>
              <p className="option-note">Technical bias only. Verify liquidity, spread, and risk before placing any trade.</p>
            </> : !optionsError && <div className="inline-loading">Loading option chain…</div>}
          </section>
        </aside>
      </div>
      <div className="dashboard-footer"><span>MARKET DATA IS DELAYED / SUBJECT TO EXCHANGE AVAILABILITY</span><span>NO ORDERS ARE PLACED FROM THIS VIEW</span></div>
    </main>
  );
}
