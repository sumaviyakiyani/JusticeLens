'use client'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { useMemo, useRef, type MutableRefObject } from 'react'
import { PRODUCTS, type Product } from '@/lib/products'
import { MAP_W, MAP_H, ISLAMABAD, lonLat, fitZ, makeMapTexture, makeGlowTexture, drawIcon, buildNetwork } from './mapData'

type Props = {
  active: string | null; intro: string | null; reduced: boolean; hovered: string | null
  labels: MutableRefObject<(HTMLElement | null)[]>
  onSelect: (slug: string) => void; onHover: (slug: string | null) => void
}
const damp = THREE.MathUtils.damp
const find = (s: string | null) => PRODUCTS.find(p => p.slug === s) ?? null

function Rig({ active, intro, reduced }: Pick<Props, 'active' | 'intro' | 'reduced'>) {
  const { camera, size, pointer } = useThree()
  const ready = useRef(false), look = useRef(new THREE.Vector2())
  useFrame((_, dt) => {
    const baseZ = fitZ(size.width / size.height), cam = camera
    if (!ready.current) {
      ready.current = true
      const it = find(intro)
      if (it) { const [x, y] = lonLat(...it.pos); cam.position.set(x, y, 2.4); look.current.set(x, y) }
      else cam.position.set(0, 0, reduced ? baseZ : baseZ + 5)
    }
    const t = find(active); let tx = 0, ty = 0, tz = baseZ, lx = 0, ly = 0
    if (t) { [tx, ty] = lonLat(...t.pos); lx = tx; ly = ty; tz = 2.4 }
    else if (!reduced) { tx = pointer.x * 0.6; ty = pointer.y * 0.35 }
    const k = reduced ? 60 : 2.3
    cam.position.set(damp(cam.position.x, tx, k, dt), damp(cam.position.y, ty, k, dt), damp(cam.position.z, tz, k, dt))
    look.current.set(damp(look.current.x, lx, k, dt), damp(look.current.y, ly, k, dt))
    cam.lookAt(look.current.x, look.current.y, 0)
  })
  return null
}

function Network({ reduced }: { reduced: boolean }) {
  const { pts, edges } = useMemo(buildNetwork, [])
  const glow = useMemo(makeGlowTexture, [])
  const lines = useMemo(() => { const a = new Float32Array(edges.length * 6); edges.forEach(([i, j], n) => a.set([pts[i][0], pts[i][1], 0.04, pts[j][0], pts[j][1], 0.04], n * 6)); return a }, [pts, edges])
  const nodes = useMemo(() => new Float32Array(pts.flatMap(p => [p[0], p[1], 0.06])), [pts])
  const pulses = useMemo(() => Array.from({ length: 30 }, (_, i) => ({ e: (i * 7) % edges.length, t: (i * 0.137) % 1, s: 0.12 + (i % 5) * 0.04 })), [edges])
  const pulseArr = useMemo(() => new Float32Array(pulses.length * 3), [pulses])
  const pg = useRef<THREE.BufferGeometry>(null!), ring = useRef<THREE.Mesh>(null!)
  const place = () => pulses.forEach((p, n) => {
    const [i, j] = edges[p.e]; pulseArr.set([pts[i][0] + (pts[j][0] - pts[i][0]) * p.t, pts[i][1] + (pts[j][1] - pts[i][1]) * p.t, 0.08], n * 3)
  })
  useMemo(place, [])
  useFrame((s, dt) => {
    if (reduced) return
    pulses.forEach(p => { p.t += dt * p.s; if (p.t > 1) { p.t = 0; p.e = (p.e * 5 + 3) % edges.length } })
    place(); pg.current.attributes.position.needsUpdate = true
    const k = (s.clock.elapsedTime % 2.4) / 2.4; ring.current.scale.setScalar(0.3 + k * 1.1); (ring.current.material as THREE.MeshBasicMaterial).opacity = 0.8 * (1 - k)
  })
  const [ix, iy] = pts[ISLAMABAD]
  return (<>
    <lineSegments><bufferGeometry><bufferAttribute attach="attributes-position" args={[lines, 3]} /></bufferGeometry>
      <lineBasicMaterial color="#5fd0ff" transparent opacity={0.32} blending={THREE.AdditiveBlending} depthWrite={false} /></lineSegments>
    <points><bufferGeometry><bufferAttribute attach="attributes-position" args={[nodes, 3]} /></bufferGeometry>
      <pointsMaterial map={glow} color="#9fe6ff" size={9} sizeAttenuation={false} transparent blending={THREE.AdditiveBlending} depthWrite={false} /></points>
    <points><bufferGeometry ref={pg}><bufferAttribute attach="attributes-position" args={[pulseArr, 3]} /></bufferGeometry>
      <pointsMaterial map={glow} color="#ffffff" size={7} sizeAttenuation={false} transparent blending={THREE.AdditiveBlending} depthWrite={false} /></points>
    <mesh ref={ring} position={[ix, iy, 0.07]}><ringGeometry args={[0.28, 0.3, 48]} /><meshBasicMaterial color="#9fe6ff" transparent opacity={0.6} depthWrite={false} /></mesh>
  </>)
}

function Portal({ p, index, active, hovered, reduced, labels, onSelect, onHover }: { p: Product; index: number } & Props) {
  const g = useRef<THREE.Group>(null!), halo = useRef<THREE.Mesh>(null!), sat = useRef<THREE.Mesh>(null!)
  const fade = useRef(1), lab = useRef(1), v = useMemo(() => new THREE.Vector3(), [])
  const tex = useMemo(() => drawIcon(p.slug, p.color), [p]), glow = useMemo(makeGlowTexture, [])
  const [x, y] = lonLat(...p.pos)
  useFrame((s, dt) => {
    const t = s.clock.elapsedTime, isA = active === p.slug, dim = !!active && !isA
    const base = Math.min(2, Math.max(1, fitZ(s.size.width / s.size.height) / 11.4) ** 0.85)
    const sc = base * (1 + (hovered === p.slug ? 0.12 : 0) + (isA ? 0.3 : 0))
    g.current.scale.setScalar(damp(g.current.scale.x || 1, sc, 6, dt))
    g.current.position.set(x, y + (reduced ? 0 : Math.sin(t * 0.9 + index * 1.7) * 0.07), 0.5)
    if (!reduced) sat.current.position.set(Math.cos(t * 0.6 + index * 1.6) * 0.86, Math.sin(t * 0.6 + index * 1.6) * 0.86, 0)
    fade.current = damp(fade.current, dim ? 0.08 : 1, 5, dt); lab.current = damp(lab.current, active ? 0 : 1, 6, dt)
    halo.current.userData.base = isA ? 1 : hovered === p.slug ? 0.95 : 0.55
    g.current.traverse(o => { const m = (o as THREE.Mesh).material as THREE.Material | undefined; if (m && 'opacity' in m) (m as THREE.Material).opacity = (o.userData.base ?? 1) * fade.current })
    const el = labels.current[index]
    if (el) {
      v.set(g.current.position.x, g.current.position.y - 0.8 * g.current.scale.x, 0.5).project(s.camera)
      el.style.transform = `translate(${(v.x * 0.5 + 0.5) * s.size.width}px,${(-v.y * 0.5 + 0.5) * s.size.height}px) translate(-50%,0)`
      el.style.opacity = String(lab.current); el.style.pointerEvents = active ? 'none' : 'auto'
    }
  })
  return (
    <group ref={g} onClick={e => { e.stopPropagation(); onSelect(p.slug) }}
      onPointerOver={e => { e.stopPropagation(); onHover(p.slug); document.body.style.cursor = 'pointer' }}
      onPointerOut={() => { onHover(null); document.body.style.cursor = '' }}>
      <mesh ref={halo} raycast={() => null} position={[0, 0, -0.02]}><planeGeometry args={[2.3, 2.3]} />
        <meshBasicMaterial map={glow} color={p.color} transparent blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} /></mesh>
      <mesh><circleGeometry args={[0.62, 64]} /><meshBasicMaterial map={tex} transparent toneMapped={false} /></mesh>
      <mesh position={[0, 0, 0.01]}><ringGeometry args={[0.62, 0.68, 96]} /><meshBasicMaterial color={p.color} transparent toneMapped={false} /></mesh>
      <mesh raycast={() => null}><ringGeometry args={[0.84, 0.848, 128]} /><meshBasicMaterial color={p.color} transparent opacity={0.4} userData={{}} toneMapped={false} /></mesh>
      <mesh ref={sat} raycast={() => null} position={[0.86, 0, 0]}><sphereGeometry args={[0.045, 12, 12]} /><meshBasicMaterial color="#ffffff" transparent toneMapped={false} /></mesh>
    </group>
  )
}

export default function WorldScene(props: Props) {
  const map = useMemo(() => (typeof document === 'undefined' ? null : makeMapTexture()), [])
  return (
    <Canvas dpr={[1, 1.75]} gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }} camera={{ fov: 38, position: [0, 0, 14], near: 0.1, far: 80 }}>
      <Rig active={props.active} intro={props.intro} reduced={props.reduced} />
      {map && <mesh><planeGeometry args={[MAP_W, MAP_H]} /><meshBasicMaterial map={map} transparent toneMapped={false} /></mesh>}
      <Network reduced={props.reduced} />
      {PRODUCTS.map((p, i) => <Portal key={p.slug} p={p} index={i} {...props} />)}
    </Canvas>
  )
}
