import React, { useState, useEffect } from 'react';
import axios from 'axios';

export default function SettingsDashboard() {
  const [currentMode, setCurrentMode] = useState('LOCAL');
  const [modes, setModes] = useState({});
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchModes();
  }, []);

  const fetchModes = async () => {
    try {
      const response = await axios.get('http://localhost:5001/api/modes');
      setModes(response.data);
    } catch (error) {
      console.error('Error fetching modes:', error);
    }
  };

  const switchMode = async (mode) => {
    setLoading(true);
    try {
      await axios.post('http://localhost:5001/api/config/mode', { mode });
      setCurrentMode(mode);
    } catch (error) {
      console.error('Error switching mode:', error);
    }
    setLoading(false);
  };

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold text-white">Operating Modes</h2>
      
      <div className="grid grid-cols-3 gap-6">
        {Object.entries(modes).map(([modeKey, modeData]) => (
          <div key={modeKey} className={`rounded-lg p-6 border-2 cursor-pointer transition ${currentMode === modeKey ? 'bg-blue-900 border-blue-500' : 'bg-slate-800 border-slate-700 hover:border-blue-500'}`} onClick={() => switchMode(modeKey)}>
            <h3 className="text-xl font-bold text-white mb-4">{modeKey}</h3>
            <div className="space-y-2 text-sm text-gray-300">
              <p><span className="font-semibold">Cost:</span> ₹{modeData.cost}/day</p>
              <p><span className="font-semibold">API Calls:</span> {modeData.api_calls}</p>
              <div>
                <p className="font-semibold mb-2">Features:</p>
                <ul className="list-disc list-inside">
                  {modeData.features?.map((f, i) => <li key={i}>{f}</li>)}
                </ul>
              </div>
            </div>
            {currentMode === modeKey && <p className="text-green-400 mt-4 font-bold">✓ Active</p>}
          </div>
        ))}
      </div>
    </div>
  );
}
