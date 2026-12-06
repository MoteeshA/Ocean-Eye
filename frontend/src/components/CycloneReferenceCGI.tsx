import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Html, OrbitControls } from '@react-three/drei';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import './CycloneAnatomy.css';

/*
 * Cyclone anatomy: a labelled, procedurally built model of a mature tropical
 * cyclone. It is a teaching model with typical dimensions, not an observation;
 * the live 3D view (NrtStructureView) shows real satellite data.
 */

type Part = 'eye' | 'eyewall' | 'cdo' | 'bands' | 'inflow' | 'outflow';
const PARTS: { id: Part; name: string; size: string; text: string }[] = [
  { id: 'eye', name: 'Eye', size: '20–60 km across', text: 'Air sinks and warms here, so skies are often clear and winds light. On infrared the eye shows as a warm spot ringed by very cold cloud.' },
  { id: 'eyewall', name: 'Eyewall', size: 'Tops 15–18 km high', text: 'A ring of towering thunderstorms around the eye with the strongest winds and heaviest rain. A colder, more complete eyewall usually means a stronger storm.' },
  { id: 'cdo', name: 'Central dense overcast', size: '200–400 km across', text: 'The thick cirrus canopy over the core. Satellite analysts measure its coldest tops and size to estimate intensity (the Dvorak technique).' },
  { id: 'bands', name: 'Rain bands', size: 'Spiral out 100s of km', text: 'Curved bands of showers and thunderstorms spiralling into the core. Gusty squalls and tornadoes can occur in them well before landfall.' },
  { id: 'inflow', name: 'Low-level inflow', size: 'Lowest 1–2 km', text: 'Moist air spirals inward over warm ocean (anticlockwise in the north, clockwise in the south), feeding the storm with heat and moisture.' },
  { id: 'outflow', name: 'Upper outflow', size: '12–16 km up', text: 'Air rises in the eyewall and fans out at the top, turning the other way. Strong, unblocked outflow lets the storm keep strengthening.' },
];

const EYE = 0.45, WALL = 1.05, CORE = 3.0, EDGE = 6.2;
const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const smooth = (a: number, b: number, x: number) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
function hash(x: number, y: number) { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); }
function noise(x: number, y: number) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
  const a = hash(xi, yi), b = hash(xi + 1, yi), c = hash(xi, yi + 1), d = hash(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

/** Cloud-top height (0..1) at radius r and angle a: eye, eyewall, canopy and spiral bands. */
function cloudHeight(r: number, a: number) {
  const eye = smooth(EYE * 0.7, EYE * 1.15, r);
  const wall = Math.exp(-((r - (EYE + WALL) / 2) ** 2) / 0.12);
  const canopy = (1 - smooth(WALL * 1.1, CORE * 0.95, r)) * 0.86;
  let bands = 0;
  for (let k = 0; k < 3; k++) {
    const phase = a + Math.log(Math.max(r, 0.01)) * 2.4 - (k * Math.PI * 2) / 3;
    bands = Math.max(bands, Math.pow(Math.max(0, Math.cos(phase)), 6) * (smooth(1.2, 2.0, r) * (1 - smooth(4.8, EDGE, r))));
  }
  const n = noise(r * 2.2 + Math.cos(a) * 3, Math.sin(a) * 3 + r) * 0.22;
  return clamp(eye * Math.max(wall, canopy, bands * 0.46) + n * (r > EYE ? 1 : 0) * (1 - smooth(4.5, EDGE, r)) * 0.6);
}

const RAMP = ['#4a5058', '#a2a9b0', '#e8ecf0', '#3cbed7', '#00287a', '#007b3c', '#21ff00', '#e3dd00', '#ff2e00', '#c80000'].map(c => new THREE.Color(c));
function rampColor(h: number, ir: boolean) {
  if (!ir) return new THREE.Color().setHSL(0.6, 0.06, 0.55 + h * 0.4);
  const p = clamp(h) * (RAMP.length - 1), lo = Math.floor(p), hi = Math.min(RAMP.length - 1, lo + 1);
  return RAMP[lo].clone().lerp(RAMP[hi], p - lo);
}

function Canopy({ southern, ir, cut, spin }: { southern: boolean; ir: boolean; cut: boolean; spin: boolean }) {
  const ref = useRef<THREE.Mesh>(null);
  const geometry = useMemo(() => {
    const rings = 120, segs = 220, pos: number[] = [], col: number[] = [], idx: number[] = [];
    for (let i = 0; i <= rings; i++) {
      const r = (i / rings) * EDGE;
      for (let j = 0; j <= segs; j++) {
        const a = (j / segs) * Math.PI * 2;
        const h = cloudHeight(r, a);
        pos.push(Math.cos(a) * r, 0.15 + h * 2.4, Math.sin(a) * r);
        const c = rampColor(h, ir);
        col.push(c.r, c.g, c.b);
      }
    }
    for (let i = 0; i < rings; i++) for (let j = 0; j < segs; j++) {
      const a = i * (segs + 1) + j, b = a + 1, c = a + segs + 1, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    g.setIndex(idx);
    g.computeVertexNormals();
    return g;
  }, [ir]);
  const { gl } = useThree();
  useEffect(() => { gl.localClippingEnabled = true; }, [gl]);
  const plane = useMemo(() => new THREE.Plane(new THREE.Vector3(0, 0, -1), 0), []);
  const material = useMemo(() => new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, metalness: 0, side: THREE.DoubleSide, flatShading: false }), []);
  useEffect(() => { material.clippingPlanes = cut ? [plane] : []; material.needsUpdate = true; }, [cut, material, plane]);
  useEffect(() => () => { geometry.dispose(); }, [geometry]);
  useFrame((_, dt) => { if (ref.current && spin) ref.current.rotation.y += (southern ? -1 : 1) * dt * 0.12; });
  return <mesh ref={ref} geometry={geometry} material={material} scale={[1, 1, southern ? -1 : 1]} />;
}

/** Air parcels: spiralling in near the surface, rising in the eyewall, fanning out on top. */
function Flow({ southern, show }: { southern: boolean; show: { inflow: boolean; outflow: boolean } }) {
  const count = 900;
  const inRef = useRef<THREE.Points>(null), outRef = useRef<THREE.Points>(null);
  const seeds = useMemo(() => Array.from({ length: count }, (_, i) => ({ a: hash(i, 1) * Math.PI * 2, t: hash(i, 2) })), []);
  const inGeo = useMemo(() => new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(count * 3), 3)), []);
  const outGeo = useMemo(() => new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(count * 3), 3)), []);
  useFrame((_, dt) => {
    const dir = southern ? -1 : 1;
    const ip = inGeo.getAttribute('position') as THREE.BufferAttribute, op = outGeo.getAttribute('position') as THREE.BufferAttribute;
    for (let i = 0; i < count; i++) {
      const s = seeds[i];
      s.t = (s.t + dt * 0.07) % 1;
      // Inflow: radius shrinks from the edge to the eyewall, turning cyclonically.
      const rin = EDGE - (EDGE - WALL) * s.t, ain = s.a + dir * s.t * 4.2;
      ip.setXYZ(i, Math.cos(ain) * rin, 0.12 + 0.08 * s.t, Math.sin(ain) * rin);
      // Outflow: radius grows from the eyewall top, turning the other way.
      const rout = WALL + (EDGE + 0.6 - WALL) * s.t, aout = s.a - dir * s.t * 2.0;
      op.setXYZ(i, Math.cos(aout) * rout, 2.75 + 0.25 * s.t, Math.sin(aout) * rout);
    }
    ip.needsUpdate = true; op.needsUpdate = true;
  });
  return <>
    {show.inflow && <points ref={inRef} geometry={inGeo}><pointsMaterial size={0.1} color="#8ab4ff" transparent opacity={0.95} /></points>}
    {show.outflow && <points ref={outRef} geometry={outGeo}><pointsMaterial size={0.1} color="#c58bff" transparent opacity={0.9} /></points>}
  </>;
}

function Ocean() {
  return <group>
    <mesh rotation={[-Math.PI / 2, 0, 0]}><circleGeometry args={[EDGE + 1.6, 96]} /><meshStandardMaterial color="#0e2638" roughness={0.6} metalness={0.1} /></mesh>
    {[1, 2, 3, 4, 5, 6].map(r => <mesh key={r} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.005, 0]}><ringGeometry args={[r - 0.006, r + 0.006, 128]} /><meshBasicMaterial color="#6d7681" transparent opacity={0.18} /></mesh>)}
  </group>;
}

const LABEL_POS: Record<Part, [number, number, number]> = {
  eye: [0, 0.6, 0], eyewall: [WALL * 0.95, 2.8, 0], cdo: [-2.0, 2.2, -1.0], bands: [3.6, 1.4, 2.6], inflow: [-5.0, 0.4, 2.4], outflow: [4.6, 3.3, -3.4],
};

function Labels({ active, onPick }: { active: Part; onPick: (p: Part) => void }) {
  return <>{PARTS.map(p => (
    <Html key={p.id} position={LABEL_POS[p.id]} center zIndexRange={[20, 0]}>
      <button className={`ca-tag${active === p.id ? ' on' : ''}`} onClick={() => onPick(p.id)}>{p.name}</button>
    </Html>
  ))}</>;
}

export default function CycloneReferenceCGI({ onClose }: { onClose: () => void }) {
  const [southern, setSouthern] = useState(false);
  const [ir, setIr] = useState(true);
  const [cut, setCut] = useState(false);
  const [spin, setSpin] = useState(true);
  const [labels, setLabels] = useState(true);
  const [active, setActive] = useState<Part>('eyewall');
  const part = PARTS.find(p => p.id === active)!;
  return (
    <div className="ca" aria-label="Cyclone anatomy model">
      <Canvas camera={{ position: [7.5, 7, 9.5], fov: 40 }} dpr={[1, 1.75]} gl={{ antialias: true }}>
        <color attach="background" args={['#07090c']} />
        <fog attach="fog" args={['#07090c', 16, 34]} />
        <hemisphereLight intensity={0.8} color="#f2f5f8" groundColor="#0b1420" />
        <directionalLight position={[-6, 10, 6]} intensity={1.4} />
        <Ocean />
        <Canopy southern={southern} ir={ir} cut={cut} spin={spin} />
        <Flow southern={southern} show={{ inflow: active === 'inflow', outflow: active === 'outflow' }} />
        {labels && <Labels active={active} onPick={setActive} />}
        <OrbitControls makeDefault enableDamping minDistance={6} maxDistance={24} maxPolarAngle={Math.PI / 2.05} />
      </Canvas>
      <header className="ca-title">
        <button className="ca-back" onClick={onClose}>← Back</button>
        <h2>Cyclone anatomy</h2>
        <p>A labelled model of a mature tropical cyclone with typical dimensions. Pick a part to learn what it does.</p>
      </header>
      <div className="ca-tools">
        <div className="ca-seg" role="group" aria-label="Hemisphere"><button aria-pressed={!southern} onClick={() => setSouthern(false)}>Northern</button><button aria-pressed={southern} onClick={() => setSouthern(true)}>Southern</button></div>
        <div className="ca-seg" role="group" aria-label="Colour"><button aria-pressed={ir} onClick={() => setIr(true)}>Infrared colours</button><button aria-pressed={!ir} onClick={() => setIr(false)}>Natural</button></div>
        <button className="ca-btn" aria-pressed={cut} onClick={() => setCut(v => !v)}>Cut in half</button>
        <button className="ca-btn" aria-pressed={spin} onClick={() => setSpin(v => !v)}>Rotate</button>
        <button className="ca-btn" aria-pressed={labels} onClick={() => setLabels(v => !v)}>Labels</button>
      </div>
      <aside className="ca-panel">
        <nav>{PARTS.map(p => <button key={p.id} aria-pressed={active === p.id} onClick={() => setActive(p.id)}>{p.name}</button>)}</nav>
        <h3>{part.name}</h3>
        <span>{part.size}</span>
        <p>{part.text}</p>
        <small>Teaching model, not an observation. Height and colour follow typical cloud-top temperatures: colder tops are taller and redder.</small>
      </aside>
    </div>
  );
}
