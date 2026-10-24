"use client";

// Full bleed spectral terrain. A rolling spectrogram (frequency across, time into the distance) is written to
// a data texture every frame and displaced in the vertex shader. The fragment shader splits the height
// field per color channel for the chromatic fringe and draws a hairline contour grid.

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { BINS, signal } from "@/lib/signal";

const ROWS = 160;
// History rows per second. 160 rows at 40 per second is four seconds of terrain.
const ROW_RATE = 40;

const vertex = /* glsl */ `
  uniform sampler2D uSpec;
  uniform float uAmp;
  varying vec2 vUv;
  varying float vH;
  varying float vDepth;
  void main() {
    vUv = uv;
    float h = texture2D(uSpec, uv).r;
    // Keep the edges calm so the terrain reads as a landscape, not a slab.
    float edge = smoothstep(0.0, 0.08, uv.x) * smoothstep(1.0, 0.9, uv.x);
    vH = h * edge;
    vec3 p = position;
    p.z += pow(vH, 1.35) * uAmp;
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }
`;

const fragment = /* glsl */ `
  uniform sampler2D uSpec;
  uniform float uTime;
  uniform vec3 uA;
  uniform vec3 uB;
  uniform vec3 uC;
  varying vec2 vUv;
  varying float vH;
  varying float vDepth;

  float grid(vec2 uv, vec2 n) {
    vec2 g = abs(fract(uv * n - 0.5) - 0.5) / fwidth(uv * n);
    return 1.0 - min(min(g.x, g.y), 1.0);
  }

  void main() {
    vec2 tuv = vUv;
    float off = 0.0045;
    float hr = texture2D(uSpec, tuv + vec2(off, 0.0)).r;
    float hb = texture2D(uSpec, tuv - vec2(off, 0.0)).r;
    vec3 base = mix(uA, uB, smoothstep(0.05, 0.55, vH));
    base = mix(base, uC, smoothstep(0.55, 0.95, vH));
    vec3 fringe = vec3(hr, vH, hb);
    float lines = grid(vUv, vec2(64.0, 80.0));
    float contour = 1.0 - smoothstep(0.0, 0.06, abs(fract(vH * 9.0) - 0.5) * 2.0 - 0.9);
    vec3 col = base * (0.02 + 0.8 * vH * vH) + fringe * 0.22 * vH;
    col += lines * mix(vec3(0.14, 0.16, 0.24), base, 0.7) * (0.45 + 1.5 * vH);
    col += contour * base * 0.22;
    float scan = 0.94 + 0.06 * sin(gl_FragCoord.y * 1.6 + uTime * 6.0);
    float fog = exp(-pow(vDepth * 0.04, 2.0));
    gl_FragColor = vec4(col * scan * fog, 1.0);
  }
`;

function Field({ reduced }: { reduced: boolean }) {
  const mesh = useRef<THREE.Mesh>(null);
  const { camera } = useThree();
  const { data, texture, uniforms } = useMemo(() => {
    const data = new Uint8Array(BINS * ROWS * 4);
    const texture = new THREE.DataTexture(data, BINS, ROWS, THREE.RGBAFormat);
    texture.magFilter = THREE.LinearFilter;
    texture.minFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    const uniforms = {
      uSpec: { value: texture },
      uAmp: { value: 3.6 },
      uTime: { value: 0 },
      uA: { value: new THREE.Color("#3a0ca3") },
      uB: { value: new THREE.Color("#ff2e88") },
      uC: { value: new THREE.Color("#4df3ff") },
    };
    return { data, texture, uniforms };
  }, []);
  const acc = useRef(0);

  // Writes the current spectrum into the first n rows after shifting the history n rows back.
  const push = useMemo(
    () => (n: number) => {
      const row = BINS * 4;
      n = Math.min(n, ROWS);
      data.copyWithin(row * n, 0, row * (ROWS - n));
      const s = signal.spectrum;
      for (let r = 0; r < n; r++) {
        for (let i = 0; i < BINS; i++) {
          const v = Math.round(s[i] * 255);
          const k = r * row + i * 4;
          data[k] = v;
          data[k + 1] = v;
          data[k + 2] = v;
          data[k + 3] = 255;
        }
      }
    },
    [data],
  );

  // Prefill the whole history so the first frame shows a full landscape instead of a flat plane.
  useEffect(() => {
    for (let r = 0; r < ROWS; r++) {
      signal.tick(1 / ROW_RATE);
      push(1);
    }
    texture.needsUpdate = true;
  }, [push, texture]);

  useEffect(() => () => texture.dispose(), [texture]);

  useFrame((state, dt) => {
    signal.tick(Math.min(dt, 0.05));
    uniforms.uTime.value = state.clock.elapsedTime;
    // Advance by wall time, not frame count, so slow devices scroll at the same speed.
    acc.current += Math.min(dt, 0.5);
    const step = reduced ? 1 / 8 : 1 / ROW_RATE;
    const n = Math.floor(acc.current / step);
    if (n < 1) return;
    acc.current -= n * step;
    push(n);
    texture.needsUpdate = true;
    if (!reduced) {
      const t = state.clock.elapsedTime;
      camera.position.x = Math.sin(t * 0.07) * 0.8;
      camera.lookAt(0, -0.2, -4);
    }
  });

  return (
    <mesh ref={mesh} rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.1, -7]}>
      <planeGeometry args={[22, 26, BINS * 2 - 1, ROWS - 1]} />
      <shaderMaterial vertexShader={vertex} fragmentShader={fragment} uniforms={uniforms} />
    </mesh>
  );
}

export default function Terrain({ reduced }: { reduced: boolean }) {
  return (
    <Canvas
      className="!fixed inset-0 -z-10"
      dpr={[1, 1.75]}
      gl={{ antialias: true, powerPreference: "high-performance", preserveDrawingBuffer: true }}
      camera={{ position: [0, 2.4, 5], fov: 52, near: 0.1, far: 60 }}
      onCreated={({ camera, gl }) => {
        camera.lookAt(0, -0.2, -4);
        gl.setClearColor("#040406");
      }}
      aria-hidden
    >
      <Field reduced={reduced} />
    </Canvas>
  );
}
