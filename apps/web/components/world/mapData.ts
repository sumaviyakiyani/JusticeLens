import * as THREE from 'three'
import { feature } from 'topojson-client'
import land from 'world-atlas/land-110m.json'
import { PRODUCTS } from '@/lib/products'

export const MAP_W = 16, MAP_H = 8
export const lonLat = (lon: number, lat: number): [number, number] => [(lon / 180) * (MAP_W / 2), (lat / 90) * (MAP_H / 2)]
export const fitZ = (aspect: number) => Math.max(9.3, 14 / (aspect * 0.688))

const CITIES: [number, number][] = [[-122,37],[-118,34],[-96,33],[-87,41],[-74,40],[-79,43],[-99,19],[-80,26],[-75,5],[-77,-12],[-47,-23],[-58,-34],[-70,-33],[0,51],[2,48],[13,52],[12,42],[-3,40],[30,60],[37,55],[30,31],[3,6],[18,-34],[36,-1],[28,-26],[55,25],[51,35],[72,19],[77,28],[88,23],[100,13],[104,1],[121,31],[116,40],[139,35],[127,37],[151,-33],[115,-32],[174,-37],[67,24],[69,41],[90,60],[135,60],[-150,62],[-100,60],[-40,65],[18,69],[47,-19],[10,36],[73,33.7]]
export const ISLAMABAD = CITIES.length - 1

export function buildNetwork() {
  const pts: [number, number][] = [...CITIES, ...PRODUCTS.map(p => p.pos)].map(([a, b]) => lonLat(a, b))
  const seen = new Set<string>(), edges: [number, number][] = []
  pts.forEach((p, i) => {
    pts.map((q, j) => [j, Math.hypot(p[0] - q[0], p[1] - q[1])] as [number, number])
      .filter(([j]) => j !== i).sort((a, b) => a[1] - b[1]).slice(0, 3).forEach(([j]) => {
        const k = i < j ? `${i}-${j}` : `${j}-${i}`
        if (!seen.has(k)) { seen.add(k); edges.push([i, j]) }
      })
  })
  return { pts, edges }
}

export function makeMapTexture() {
  const W = 2560, H = 1280, c = document.createElement('canvas'); c.width = W; c.height = H
  const x = c.getContext('2d')!
  const fc: any = feature(land as any, (land as any).objects.land)
  x.fillStyle = 'rgba(32,104,150,0.5)'; x.strokeStyle = 'rgba(90,190,240,0.35)'; x.lineWidth = 1.5
  for (const f of fc.features ?? [fc]) {
    const g = f.geometry, polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
    for (const poly of polys) {
      x.beginPath()
      for (const ring of poly) ring.forEach(([lo, la]: number[], i: number) => {
        const px = ((lo + 180) / 360) * W, py = ((90 - la) / 180) * H
        i ? x.lineTo(px, py) : x.moveTo(px, py)
      })
      x.fill('evenodd'); x.stroke()
    }
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4
  return t
}

export function makeGlowTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 128
  const x = c.getContext('2d')!, g = x.createRadialGradient(64, 64, 0, 64, 64, 64)
  g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.25, 'rgba(255,255,255,0.45)'); g.addColorStop(1, 'rgba(255,255,255,0)')
  x.fillStyle = g; x.fillRect(0, 0, 128, 128)
  return new THREE.CanvasTexture(c)
}

export function drawIcon(slug: string, color: string) {
  const S = 512, c = document.createElement('canvas'); c.width = c.height = S
  const x = c.getContext('2d')!, g = x.createRadialGradient(S / 2, S / 2, 20, S / 2, S / 2, S / 2)
  g.addColorStop(0, '#0e3556'); g.addColorStop(1, '#04182c'); x.fillStyle = g; x.fillRect(0, 0, S, S)
  x.strokeStyle = '#eaf8ff'; x.lineWidth = 14; x.lineCap = 'round'; x.lineJoin = 'round'; x.shadowColor = color; x.shadowBlur = 24
  const L = (...p: number[][]) => { x.beginPath(); p.forEach((q, i) => i ? x.lineTo(q[0], q[1]) : x.moveTo(q[0], q[1])); x.stroke() }
  if (slug === 'contracts') {
    L([160,100],[300,100],[350,150],[350,410],[160,410],[160,100]); L([300,100],[300,150],[350,150]); L([200,210],[310,210]); L([200,260],[310,260])
    x.beginPath(); x.moveTo(200,350); x.bezierCurveTo(230,300,250,380,280,330); x.bezierCurveTo(295,305,310,345,320,340); x.stroke()
  } else if (slug === 'rights') {
    L([256,124],[256,400]); L([190,410],[322,410]); L([130,170],[382,170])
    for (const px of [130, 382]) { L([px,170],[px-40,290]); L([px,170],[px+40,290]); x.beginPath(); x.arc(px,290,46,0,Math.PI); x.stroke() }
    x.beginPath(); x.arc(256,110,14,0,Math.PI * 2); x.stroke()
  } else if (slug === 'fraud') {
    x.beginPath(); x.moveTo(256,90); x.lineTo(380,135); x.lineTo(380,255); x.bezierCurveTo(380,340,320,390,256,420); x.bezierCurveTo(192,390,132,340,132,255); x.lineTo(132,135); x.closePath(); x.stroke()
    x.beginPath(); x.arc(240,235,52,0,Math.PI * 2); x.stroke(); L([278,273],[330,325])
  } else {
    for (const y of [150, 235, 320]) { x.strokeRect(110, y, 292, 70); L([160,y],[160,y+70]); L([200,y+35],[350,y+35]) }
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t
}
