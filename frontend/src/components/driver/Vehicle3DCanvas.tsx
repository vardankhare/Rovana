"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import {
  Camera,
  Eye,
  Maximize2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { VehiclePhoto } from "@/components/VehiclePhoto";

export interface Vehicle3DCanvasProps {
  modelUrl: string;
  fallbackImageUrl?: string;
  modelName: string;
  category: string;
  paintHex?: string;
  colorName?: string;
}

type CameraAngleKey = "front34" | "side" | "rear34" | "top";

const CAMERA_ANGLES: Record<
  CameraAngleKey,
  { label: string; pos: [number, number, number] }
> = {
  front34: { label: "Front 3/4", pos: [3.6, 1.45, 3.8] },
  side: { label: "Side Profile", pos: [4.8, 1.15, 0.1] },
  rear34: { label: "Rear 3/4", pos: [-3.5, 1.5, -3.7] },
  top: { label: "Top View", pos: [0.1, 5.4, 1.3] },
};

function isWebGLAvailable(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl"))
    );
  } catch {
    return false;
  }
}

export default function Vehicle3DCanvas({
  modelUrl,
  fallbackImageUrl,
  modelName,
  category,
  paintHex = "#ECEFE9",
  colorName = "Pearl White",
}: Vehicle3DCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const autoRotateRef = useRef<boolean>(true);
  const paintMaterialsRef = useRef<THREE.MeshStandardMaterial[]>([]);

  const [loadingPct, setLoadingPct] = useState<number>(10);
  const [isLoaded, setIsLoaded] = useState<boolean>(false);
  const [loadFailed, setLoadFailed] = useState<boolean>(false);
  const [show2DFallback, setShow2DFallback] = useState<boolean>(false);
  const [autoRotate, setAutoRotate] = useState<boolean>(true);
  const [activeAngle, setActiveAngle] = useState<CameraAngleKey>("front34");

  useEffect(() => {
    autoRotateRef.current = autoRotate;
    if (controlsRef.current) {
      controlsRef.current.autoRotate = autoRotate;
    }
  }, [autoRotate]);

  // Dynamically update body paint color cleanly when switching demo vehicles
  useEffect(() => {
    if (paintMaterialsRef.current.length === 0) return;
    const nextColor = new THREE.Color(paintHex);
    for (const mat of paintMaterialsRef.current) {
      mat.color.copy(nextColor);
      mat.needsUpdate = true;
    }
  }, [paintHex]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || show2DFallback) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => setLoadFailed(true));
      return;
    }

    let disposed = false;
    let rafId = 0;

    const width = Math.max(280, container.clientWidth || 560);
    const height = Math.max(260, container.clientHeight || 360);

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 60);
    camera.position.set(...CAMERA_ANGLES.front34.pos);
    cameraRef.current = camera;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      Promise.resolve().then(() => {
        if (!disposed) setLoadFailed(true);
      });
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const pmremGenerator = new THREE.PMREMGenerator(renderer);
    const roomEnv = new RoomEnvironment();
    const envTex = pmremGenerator.fromScene(roomEnv, 0.04).texture;
    scene.environment = envTex;

    const hemiLight = new THREE.HemisphereLight(0xffffff, 0x3b4440, 0.85);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.9);
    keyLight.position.set(5, 8, 5);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 1;
    keyLight.shadow.camera.far = 25;
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0xd9f2e6, 0.75);
    rimLight.position.set(-5, 3, -5);
    scene.add(rimLight);

    // Subtle studio platform ring under the vehicle
    const stageGeom = new THREE.CylinderGeometry(2.4, 2.45, 0.05, 64);
    const stageMat = new THREE.MeshStandardMaterial({
      color: 0x202825,
      roughness: 0.78,
      metalness: 0.12,
      transparent: true,
      opacity: 0.28,
    });
    const stageMesh = new THREE.Mesh(stageGeom, stageMat);
    stageMesh.position.y = -0.03;
    stageMesh.receiveShadow = true;
    scene.add(stageMesh);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.enablePan = false;
    controls.minDistance = 2.6;
    controls.maxDistance = 8.4;
    controls.minPolarAngle = 0.18;
    controls.maxPolarAngle = Math.PI * 0.48;
    controls.autoRotate = autoRotateRef.current;
    controls.autoRotateSpeed = 1.4;
    controls.target.set(0, 0.48, 0);
    controls.update();
    controlsRef.current = controls;

    const onStartInteraction = () => {
      if (autoRotateRef.current) {
        autoRotateRef.current = false;
        controls.autoRotate = false;
        setAutoRotate(false);
      }
    };
    controls.addEventListener("start", onStartInteraction);

    const loader = new GLTFLoader();
    let loadedGroup: THREE.Object3D | null = null;
    paintMaterialsRef.current = [];

    loader.load(
      modelUrl,
      (gltf) => {
        if (disposed) return;
        const root = gltf.scene;

        // Normalize bounding box to a ~3.8m studio showcase span
        const box = new THREE.Box3().setFromObject(root);
        const size = new THREE.Vector3();
        box.getSize(size);
        const maxDim = Math.max(size.x, size.y, size.z, 0.01);
        const normScale = 3.85 / maxDim;

        const catLower = category.toLowerCase();
        const catHeightBoost = catLower === "suv" ? 1.13 : catLower === "hatchback" ? 1.04 : 1.0;
        const catLengthScale = catLower === "hatchback" ? 0.91 : 1.0;

        root.scale.set(
          normScale,
          normScale * catHeightBoost,
          normScale * catLengthScale
        );

        // Recompute bounds after scaling and seat cleanly on y=0
        const scaledBox = new THREE.Box3().setFromObject(root);
        const center = new THREE.Vector3();
        scaledBox.getCenter(center);
        root.position.set(-center.x, -scaledBox.min.y, -center.z);

        const bodyColor = new THREE.Color(paintHex);
        const collectedPaint: THREE.MeshStandardMaterial[] = [];

        root.traverse((obj) => {
          if (!(obj instanceof THREE.Mesh)) return;
          obj.castShadow = true;
          obj.receiveShadow = true;
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const mat of mats) {
            if (!mat || !("name" in mat)) continue;
            const matName = String(mat.name || "").toLowerCase();
            if (
              mat instanceof THREE.MeshStandardMaterial &&
              (matName.includes("paint 1") || matName.includes("paint 2"))
            ) {
              mat.color.copy(bodyColor);
              mat.needsUpdate = true;
              if (!collectedPaint.includes(mat)) {
                collectedPaint.push(mat);
              }
            }
          }
        });

        paintMaterialsRef.current = collectedPaint;
        scene.add(root);
        loadedGroup = root;
        setLoadingPct(100);
        setIsLoaded(true);
      },
      (xhr) => {
        if (disposed || !xhr.total) return;
        const pct = Math.min(95, Math.max(15, Math.round((xhr.loaded / xhr.total) * 100)));
        setLoadingPct(pct);
      },
      () => {
        if (disposed) return;
        setLoadFailed(true);
      }
    );

    const resizeObserver = new ResizeObserver((entries) => {
      if (disposed || !entries.length) return;
      const rect = entries[0].contentRect;
      const nextW = Math.max(260, Math.round(rect.width));
      const nextH = Math.max(240, Math.round(rect.height));
      camera.aspect = nextW / nextH;
      camera.updateProjectionMatrix();
      renderer.setSize(nextW, nextH);
    });
    resizeObserver.observe(container);

    const animate = () => {
      if (disposed) return;
      rafId = window.requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      disposed = true;
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      controls.removeEventListener("start", onStartInteraction);
      controls.dispose();
      stageGeom.dispose();
      stageMat.dispose();
      envTex.dispose();
      roomEnv.dispose();
      pmremGenerator.dispose();
      if (loadedGroup) {
        loadedGroup.traverse((obj) => {
          if (obj instanceof THREE.Mesh) {
            obj.geometry?.dispose();
            const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
            for (const m of mats) {
              m?.dispose();
            }
          }
        });
      }
      renderer.dispose();
      cameraRef.current = null;
      controlsRef.current = null;
      paintMaterialsRef.current = [];
    };
  }, [category, modelUrl, paintHex, show2DFallback]);

  const applyCameraPreset = (key: CameraAngleKey) => {
    setActiveAngle(key);
    const cam = cameraRef.current;
    const ctrl = controlsRef.current;
    if (!cam || !ctrl) return;
    cam.position.set(...CAMERA_ANGLES[key].pos);
    ctrl.target.set(0, 0.48, 0);
    ctrl.update();
  };

  const handleZoomStep = (factor: number) => {
    const cam = cameraRef.current;
    const ctrl = controlsRef.current;
    if (!cam || !ctrl) return;
    const offset = cam.position.clone().sub(ctrl.target);
    const nextDist = Math.min(8.4, Math.max(2.6, offset.length() * factor));
    offset.setLength(nextDist);
    cam.position.copy(ctrl.target).add(offset);
    ctrl.update();
  };

  const handleResetView = () => {
    applyCameraPreset("front34");
    setAutoRotate(true);
    if (controlsRef.current) {
      controlsRef.current.autoRotate = true;
    }
  };

  if (loadFailed || show2DFallback) {
    return (
      <div className="rounded-xl border border-[#E2E4E0] bg-[#F7F7F5] p-5 space-y-4 text-[#111312]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#EFEFED] border border-[#E2E4E0] text-[#4B524E]">
              {loadFailed ? "3D Fallback View" : "2D Photo View"}
            </span>
            <p className="text-sm font-bold text-[#111312] mt-1">{modelName}</p>
          </div>
          {!loadFailed && (
            <button
              type="button"
              onClick={() => setShow2DFallback(false)}
              className="btn-primary px-3 py-1.5 text-xs"
            >
              <Maximize2 className="h-3.5 w-3.5" />
              Return to 3D Model
            </button>
          )}
        </div>

        <div className="py-4 flex justify-center">
          <VehiclePhoto
            src={fallbackImageUrl}
            modelName={modelName}
            category={category}
            size="lg"
          />
        </div>

        <p className="text-[11px] text-[#6E7571] text-center">
          {loadFailed
            ? "WebGL or 3D GLB asset could not initialize on this device — showing fallback vehicle image."
            : `Showing reference photo for ${modelName} (${colorName}).`}
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[#E2E4E0] bg-[#F7F7F5] overflow-hidden text-[#111312]">
      {/* Viewer Top Bar */}
      <div className="px-3 sm:px-4 py-2.5 bg-white border-b border-[#E2E4E0] flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0 max-w-full">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[#14533C] px-2 py-0.5 rounded bg-[#ECF3F0] border border-[#B7D2C6] shrink-0">
            Interactive 3D GLB
          </span>
          <span className="font-semibold text-[#111312] truncate">
            {modelName} · {colorName}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setAutoRotate((prev) => !prev)}
            aria-label={autoRotate ? "Pause 3D rotation" : "Resume 3D rotation"}
            className="btn-secondary px-2.5 py-1.5 min-h-[34px] text-[11px]"
          >
            {autoRotate ? (
              <>
                <Pause className="h-3 w-3" />
                Pause
              </>
            ) : (
              <>
                <Play className="h-3 w-3" />
                Rotate
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => setShow2DFallback(true)}
            className="btn-secondary px-2.5 py-1.5 min-h-[34px] text-[11px]"
          >
            <Eye className="h-3 w-3" />
            2D Photo
          </button>
        </div>
      </div>

      {/* Interactive WebGL Stage */}
      <div className="relative h-[260px] sm:h-[340px] lg:h-[360px] w-full bg-[#EFEFED] select-none">
        <div
          ref={containerRef}
          aria-label={`Interactive 3D viewer for ${modelName}`}
          className="h-full w-full touch-none cursor-grab active:cursor-grabbing"
        />

        {!isLoaded && (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-[#EFEFED]/90 p-4 text-center space-y-2.5">
            <RefreshCw className="h-6 w-6 animate-spin text-[#14533C]" />
            <p className="text-xs font-semibold text-[#111312]">
              Loading interactive 3D car model ({loadingPct}%)...
            </p>
            <div className="w-44 h-1.5 rounded-full bg-white border border-[#E2E4E0] overflow-hidden">
              <div
                className="h-full bg-[#14533C] transition-all duration-150"
                style={{ width: `${loadingPct}%` }}
              />
            </div>
          </div>
        )}

        {/* Quick Zoom Overlay Buttons */}
        <div className="absolute bottom-3 right-3 flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => handleZoomStep(0.82)}
            aria-label="Zoom in 3D vehicle"
            title="Zoom in"
            className="h-9 w-9 sm:h-8 sm:w-8 rounded-lg bg-white border border-[#C7CBC4] text-[#111312] hover:bg-[#F7F7F5] flex items-center justify-center shadow-sm cursor-pointer"
          >
            <ZoomIn className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => handleZoomStep(1.22)}
            aria-label="Zoom out 3D vehicle"
            title="Zoom out"
            className="h-9 w-9 sm:h-8 sm:w-8 rounded-lg bg-white border border-[#C7CBC4] text-[#111312] hover:bg-[#F7F7F5] flex items-center justify-center shadow-sm cursor-pointer"
          >
            <ZoomOut className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={handleResetView}
            aria-label="Reset 3D camera view"
            title="Reset angle"
            className="h-9 w-9 sm:h-8 sm:w-8 rounded-lg bg-white border border-[#C7CBC4] text-[#111312] hover:bg-[#F7F7F5] flex items-center justify-center shadow-sm cursor-pointer"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Camera Angle Presets + Attribution */}
      <div className="px-3 sm:px-4 py-2.5 bg-white border-t border-[#E2E4E0] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 sm:pb-0 sm:flex-wrap max-w-full">
          <span className="text-[#6E7571] font-medium inline-flex items-center gap-1 mr-1 shrink-0">
            <Camera className="h-3 w-3" /> Angles:
          </span>
          {(Object.keys(CAMERA_ANGLES) as CameraAngleKey[]).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => applyCameraPreset(key)}
              className={`px-2.5 py-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md font-semibold border transition-colors shrink-0 cursor-pointer ${
                activeAngle === key
                  ? "bg-[#14533C] text-white border-[#14533C]"
                  : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:text-[#111312]"
              }`}
            >
              {CAMERA_ANGLES[key].label}
            </button>
          ))}
        </div>

        <span className="text-[#6E7571]">
          Drag/touch to rotate · Pinch/scroll to zoom · Khronos Car Concept (CC-BY-4.0)
        </span>
      </div>
    </div>
  );
}
