import { useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import EngineeringTerrain, { type TerrainState } from './EngineeringTerrain';

function Preview() {
  const pointer = useRef({ x: 0, y: 0 });
  const [state, setState] = useState<TerrainState>({ stage: 5, progress: 1, system: 0,
    topDown: false, terrain: true, structure: true, alignment: true, hydrology: true,
    paused: false, reduced: false, storytelling: false, structuralView: false });
  return <main style={{ height: '100vh', background: '#080b09', color: '#edf0e8', fontFamily: 'sans-serif' }}>
    <div style={{ position: 'absolute', inset: 0 }} onPointerMove={event => {
      const rect = event.currentTarget.getBoundingClientRect();
      pointer.current = { x: (event.clientX - rect.left) / rect.width * 2 - 1,
        y: (event.clientY - rect.top) / rect.height * 2 - 1 };
    }}><EngineeringTerrain state={state} pointer={pointer}/></div>
    <section style={{ position: 'relative', padding: 16, background: '#080b09d9', width: 290 }}>
      <h1 style={{ fontSize: 20 }}>StruvoCivil synthetic 3D preview</h1>
      <p>Illustrative geometry. Structural, hydraulic and engineering acceptance pending.</p>
      <label>Infrastructure <select value={state.system} onChange={event => setState({ ...state, system: Number(event.target.value) })}>
        {['Road', 'Bridge', 'Pipeline', 'Dam'].map((name, index) => <option key={name} value={index}>{name}</option>)}
      </select></label>
      {(['topDown', 'terrain', 'structure', 'alignment', 'hydrology', 'paused', 'reduced', 'structuralView'] as const).map(key =>
        <label key={key} style={{ display: 'block', marginTop: 10 }}><input type="checkbox" checked={state[key]}
          onChange={event => setState({ ...state, [key]: event.target.checked })}/>{key}</label>)}
    </section>
  </main>;
}
createRoot(document.getElementById('root')!).render(<Preview/>);
