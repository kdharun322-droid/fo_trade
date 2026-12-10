import React, { useEffect, useMemo, useState } from 'react';

const plot = { left: 64, right: 972, top: 28, bottom: 320, volumeTop: 352, volumeBottom: 410 };

function formatPrice(value) {
  return Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default function MarketChart({ bars = [], loading, symbol, range, interval, onRangeChange, onIntervalChange, quote, quoteError }) {
  const [hoverIndex, setHoverIndex] = useState(null);
  const visibleBars = useMemo(() => bars.slice(-450), [bars]);
  useEffect(() => { setHoverIndex(null); }, [bars, symbol, range, interval]);
  const prices = visibleBars.flatMap((bar) => [bar.high, bar.low]);
  const minPrice = prices.length ? Math.min(...prices) : 0;
  const maxPrice = prices.length ? Math.max(...prices) : 1;
  const pad = Math.max((maxPrice - minPrice) * 0.1, maxPrice * 0.001);
  const low = minPrice - pad;
  const high = maxPrice + pad;
  const step = visibleBars.length ? (plot.right - plot.left) / visibleBars.length : 0;
  const y = (value) => plot.bottom - ((value - low) / (high - low || 1)) * (plot.bottom - plot.top);
  const volumeMax = Math.max(1, ...visibleBars.map((bar) => bar.volume || 0));
  const hovered = hoverIndex == null ? visibleBars[visibleBars.length - 1] : visibleBars[hoverIndex];
  const averageLine = visibleBars.map((bar, index) => `${plot.left + index * step + step / 2},${y(bar.sma20)}`).join(' ');

  const handlePointerMove = (event) => {
    if (!visibleBars.length) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 1000;
    setHoverIndex(Math.min(visibleBars.length - 1, Math.max(0, Math.floor((x - plot.left) / step))));
  };

  return (
    <section className="market-card chart-card">
      <div className="chart-heading">
        <div>
          <div className="eyebrow">PRICE ACTION <span className="live-dot" /></div>
          <div className="chart-quote">{symbol}<span className="chart-unit"> · {{ '1m': '1 MIN', '3m': '3 MIN', '5m': '5 MIN', '15m': '15 MIN', '1d': '1 DAY' }[interval]} CANDLES</span></div>
        </div>
        <div className="chart-head-controls">
          {quote && <div className="latest-quote">
            <span className="eyebrow">LATEST QUOTE · {quote.data_source}</span>
            <strong>₹{formatPrice(quote.price)}</strong>
            <small className={quote.change_percent >= 0 ? 'positive' : 'negative'}>{quote.change_percent >= 0 ? '+' : ''}{quote.change_percent}% <i>· {quote.timestamp ? new Date(quote.timestamp).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : 'time unavailable'}</i></small>
          </div>}
          <div className="chart-switch-groups">
            <div className="range-switch interval-switch" aria-label="Candle interval">
              {[
                ['1m', '1m'], ['3m', '3m'], ['5m', '5m'], ['15m', '15m'], ['1d', '1D'],
              ].map(([value, label]) => (
                <button key={value} className={interval === value ? 'range-active' : ''} onClick={() => onIntervalChange(value)}>{label}</button>
              ))}
            </div>
            <div className="range-switch" aria-label="Chart time range">
              {['1D', '1W', '1M', '3M'].map((item) => (
                <button key={item} className={range === item ? 'range-active' : ''} onClick={() => onRangeChange(item)}>{item}</button>
              ))}
            </div>
          </div>
        </div>
      </div>
      {quoteError && <div className="quote-error">Latest quote unavailable: {quoteError}</div>}
      {loading ? <div className="chart-placeholder">Loading price history…</div> : visibleBars.length ? (
        <div className="chart-canvas-wrap">
          {hovered && <div className="ohlc-strip">
            <span className="candle-time">{hovered.time?.replace('T', ' ').slice(0, 16)}</span>
            <span>O <b>{formatPrice(hovered.open)}</b></span>
            <span>H <b>{formatPrice(hovered.high)}</b></span>
            <span>L <b>{formatPrice(hovered.low)}</b></span>
            <span>C <b>{formatPrice(hovered.close)}</b></span>
            <span className="sma-key">SMA 20</span>
          </div>}
          <svg className="market-chart" viewBox="0 0 1000 430" role="img" aria-label={`${symbol} candlestick chart`} onPointerMove={handlePointerMove} onPointerLeave={() => setHoverIndex(null)}>
            {[0, 1, 2, 3, 4].map((index) => {
              const gy = plot.top + index * ((plot.bottom - plot.top) / 4);
              const price = high - index * ((high - low) / 4);
              return <g key={index}><line x1={plot.left} x2={plot.right} y1={gy} y2={gy} className="chart-gridline" /><text x="4" y={gy + 4} className="axis-label">{formatPrice(price)}</text></g>;
            })}
            <polyline points={averageLine} className="sma-line" />
            {visibleBars.map((bar, index) => {
              const x = plot.left + index * step + step / 2;
              const candleWidth = Math.max(2, Math.min(11, step * 0.62));
              const up = bar.close >= bar.open;
              const top = Math.min(y(bar.open), y(bar.close));
              const bodyHeight = Math.max(1.6, Math.abs(y(bar.open) - y(bar.close)));
              const volumeHeight = ((bar.volume || 0) / volumeMax) * (plot.volumeBottom - plot.volumeTop);
              return <g key={`${bar.time}-${index}`} className={index === hoverIndex ? 'candle candle-hover' : 'candle'}>
                <line x1={x} x2={x} y1={y(bar.high)} y2={y(bar.low)} className={up ? 'wick up-wick' : 'wick down-wick'} />
                <rect x={x - candleWidth / 2} y={top} width={candleWidth} height={bodyHeight} rx="1" className={up ? 'candle-up' : 'candle-down'} />
                <rect x={x - candleWidth / 2} y={plot.volumeBottom - volumeHeight} width={candleWidth} height={volumeHeight} className={up ? 'volume-up' : 'volume-down'} />
              </g>;
            })}
            {hoverIndex != null && <line x1={plot.left + hoverIndex * step + step / 2} x2={plot.left + hoverIndex * step + step / 2} y1={plot.top} y2={plot.volumeBottom} className="crosshair" />}
            <text x={plot.left} y="428" className="axis-label">{visibleBars[0]?.time?.replace('T', ' ').slice(0, 16)}</text>
            <text x={plot.right} y="428" textAnchor="end" className="axis-label">{visibleBars[visibleBars.length - 1]?.time?.replace('T', ' ').slice(0, 16)}</text>
          </svg>
        </div>
      ) : <div className="chart-placeholder">Chart data is unavailable for this selection.</div>}
      <div className="chart-legend"><span><i className="legend-candle" /> Candles</span><span><i className="legend-sma" /> SMA 20</span><span><i className="legend-volume" /> Volume</span></div>
    </section>
  );
}
