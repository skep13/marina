// Webcam tracking for Stream mode: your face, arms and hands move hers, the
// way VTuber apps do. MediaPipe finds you in each webcam frame (on this Mac,
// nothing is sent anywhere and no frame is kept); Kalidokit turns the points
// into bone rotations. Whatever it can't see (hands down on the keyboard,
// out of frame) fades back to her own animation, so she never freezes.
//
// Mirrored like a mirror: raise your right hand and the hand on that side of
// the screen goes up.

import { FilesetResolver, FaceLandmarker, PoseLandmarker, HandLandmarker, Kalidokit } from './vendor/tracking-bundle.js';

const BASE = new URL('./vendor/mediapipe/', import.meta.url).href;

// Kalidokit's finger names (VRM 0) → three-vrm's (VRM 1).
const FINGERS = {
  ThumbProximal: 'ThumbMetacarpal', ThumbIntermediate: 'ThumbProximal', ThumbDistal: 'ThumbDistal',
  IndexProximal: 'IndexProximal', IndexIntermediate: 'IndexIntermediate', IndexDistal: 'IndexDistal',
  MiddleProximal: 'MiddleProximal', MiddleIntermediate: 'MiddleIntermediate', MiddleDistal: 'MiddleDistal',
  RingProximal: 'RingProximal', RingIntermediate: 'RingIntermediate', RingDistal: 'RingDistal',
  LittleProximal: 'LittleProximal', LittleIntermediate: 'LittleIntermediate', LittleDistal: 'LittleDistal',
};

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

export async function createTracker({ THREE, onStatus = () => {} }) {
  onStatus('Loading tracking…');
  const vision = await FilesetResolver.forVisionTasks(BASE);
  const opts = (file) => ({ baseOptions: { modelAssetPath: BASE + file, delegate: 'GPU' }, runningMode: 'VIDEO' });
  const [face, pose, hands] = await Promise.all([
    FaceLandmarker.createFromOptions(vision, {
      ...opts('face_landmarker.task'), numFaces: 1,
      outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true,
    }),
    PoseLandmarker.createFromOptions(vision, { ...opts('pose_landmarker_lite.task'), numPoses: 1 }),
    HandLandmarker.createFromOptions(vision, { ...opts('hand_landmarker.task'), numHands: 2 }),
  ]);

  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  let stream = null;
  let running = false;
  let lastVideoTime = -1;
  let frame = 0;

  // What the last frames saw. `seen` counts down: a part not seen lately
  // fades out rather than snapping back.
  const rig = {
    head: null, blend: {}, faceSeen: 0,
    pose: null, poseSeen: 0, armSeen: { Left: 0, Right: 0 },
    hand: { Left: null, Right: null }, handSeen: { Left: 0, Right: 0 },
  };
  // How much tracking owns each part right now, eased.
  const own = { face: 0, Left: 0, Right: 0, handLeft: 0, handRight: 0, spine: 0 };

  const mat = new THREE.Matrix4();
  const euler = new THREE.Euler();
  const quat = new THREE.Quaternion();

  function detect() {
    if (!running) return;
    const now = performance.now();
    if (video.readyState >= 2 && video.currentTime !== lastVideoTime) {
      lastVideoTime = video.currentTime;
      frame++;
      const f = face.detectForVideo(video, now);
      if (f.faceLandmarks?.length) {
        rig.faceSeen = 1;
        const m = f.facialTransformationMatrixes?.[0]?.data;
        if (m) {
          mat.fromArray(m);
          euler.setFromRotationMatrix(mat, 'YXZ');
          rig.head = { x: euler.x, y: euler.y, z: euler.z };
        }
        rig.lm = f.faceLandmarks[0];   // for tests
        const b = {};
        for (const c of f.faceBlendshapes?.[0]?.categories || []) b[c.categoryName] = c.score;
        rig.blend = b;
      }
      // Body and hands every other frame: they move slower than a face and
      // cost the most.
      if (frame % 2 === 0) {
        const p = pose.detectForVideo(video, now);
        if (p.landmarks?.length && p.worldLandmarks?.length) {
          const lm = p.landmarks[0];
          rig.pose = Kalidokit.Pose.solve(p.worldLandmarks[0], lm, {
            runtime: 'mediapipe', video, enableLegs: false,
          });
          rig.poseSeen = 1;
          // An arm counts when its elbow and wrist are really in frame.
          // MediaPipe's 11/13/15 are your left shoulder/elbow/wrist; mirrored,
          // they move her right arm.
          const vis = (i) => lm[i]?.visibility ?? 0;
          rig.armSeen.Right = Math.min(vis(13), vis(15)) > 0.6 ? 1 : 0;
          rig.armSeen.Left = Math.min(vis(14), vis(16)) > 0.6 ? 1 : 0;
        }
        const h = hands.detectForVideo(video, now);
        for (let i = 0; i < (h.landmarks?.length || 0); i++) {
          // MediaPipe names hands as if the picture were mirrored, which is
          // the mirror we want: its "Left" drives her left hand.
          const side = h.handedness?.[i]?.[0]?.categoryName === 'Left' ? 'Left' : 'Right';
          rig.hand[side] = Kalidokit.Hand.solve(h.landmarks[i], side);
          rig.handSeen[side] = 1;
        }
      }
    }
    video.requestVideoFrameCallback ? video.requestVideoFrameCallback(detect) : requestAnimationFrame(detect);
  }

  async function startCamera(deviceId) {
    stopCamera();
    stream = await navigator.mediaDevices.getUserMedia({
      video: { deviceId: deviceId ? { exact: deviceId } : undefined, width: 640, height: 480, frameRate: 30 },
      audio: false,
    });
    video.srcObject = stream;
    await video.play();
    running = true;
    detect();
    const label = stream.getVideoTracks()[0]?.label || 'camera';
    onStatus(`Tracking: ${label}`, 'ok');
    return label;
  }

  // For tests: any MediaStream (a canvas playing a picture) instead of a camera.
  async function startStream(s) {
    stopCamera();
    stream = s;
    video.srcObject = s;
    await video.play();
    running = true;
    detect();
  }

  function stopCamera() {
    running = false;
    stream?.getTracks().forEach((t) => t.stop());
    stream = null;
    video.srcObject = null;
    rig.faceSeen = rig.poseSeen = 0;
    rig.armSeen.Left = rig.armSeen.Right = rig.handSeen.Left = rig.handSeen.Right = 0;
  }

  // ── Onto her, each frame, after her own animation ───────────────────────
  // Rotations are blended over what her animation already put there, by how
  // much tracking owns that part, so she slides between the two.
  // Each bone keeps its own smoothed target, so tracking jitter is eased out
  // over a few frames; then her animated pose (set fresh every frame) is
  // blended toward it by how much tracking owns that part.
  const held = {};
  let frameDt = 1 / 60;
  function turn(humanoid, bone, r, weight, lerp, flip = true) {
    const node = humanoid.getNormalizedBoneNode(bone);
    if (!node || !r) return;
    // Kalidokit was made for VRM 0 facing away; here she faces the camera.
    euler.set(flip ? -r.x : r.x, r.y, flip ? -r.z : r.z, r.rotationOrder || 'XYZ');
    quat.setFromEuler(euler);
    if (!held[bone]) held[bone] = quat.clone();
    else held[bone].slerp(quat, Math.min(1, lerp * frameDt * 60));
    if (weight > 0.001) node.quaternion.slerp(held[bone], clamp01(weight));
  }

  const ease = (key, target, dt, up = 6, down = 2) => {
    own[key] += (target - own[key]) * Math.min(1, dt * (target > own[key] ? up : down));
    return own[key];
  };

  // Smoothed so tracking jitter doesn't reach her.
  const smooth = { head: { x: 0, y: 0, z: 0 }, blend: {} };

  function apply(vrm, dt, { lookTarget } = {}) {
    if (!vrm || !running) return;
    const hum = vrm.humanoid;
    frameDt = dt;
    const decay = Math.max(0, 1 - dt * 2.5);   // ~0.4 s to give a part up
    rig.faceSeen *= decay; rig.poseSeen *= decay;
    for (const s of ['Left', 'Right']) { rig.armSeen[s] *= decay; rig.handSeen[s] *= decay; }

    // Head and neck.
    const fw = ease('face', rig.faceSeen > 0.3 ? 1 : 0, dt);
    if (rig.head && fw > 0.001) {
      const k = Math.min(1, dt * 14);
      for (const a of ['x', 'y', 'z']) smooth.head[a] += (rig.head[a] - smooth.head[a]) * k;
      // Mirrored: your yaw and roll flip, your nod doesn't.
      const h = { x: smooth.head.x, y: -smooth.head.y, z: -smooth.head.z };
      turn(hum, 'neck', { x: h.x * 0.4, y: h.y * 0.4, z: h.z * 0.4 }, fw, 1, false);
      turn(hum, 'head', { x: h.x * 0.6, y: h.y * 0.6, z: h.z * 0.6 }, fw, 1, false);
    }

    // Face: blinks, mouth, smile, brows, and where you look.
    const em = vrm.expressionManager;
    if (em && fw > 0.001) {
      const k = Math.min(1, dt * 18);
      for (const [name, v] of Object.entries(rig.blend)) {
        smooth.blend[name] = (smooth.blend[name] ?? 0) + (v - (smooth.blend[name] ?? 0)) * k;
      }
      const b = (n) => smooth.blend[n] ?? 0;
      const mix = (name, v) => {
        const cur = em.getValue(name) ?? 0;
        em.setValue(name, cur + (v - cur) * fw);
      };
      // Blinks: a squint below 0.35 is still open, past 0.6 is shut.
      const shut = (v) => clamp01((v - 0.35) / 0.3);
      const l = shut(b('eyeBlinkRight')), r = shut(b('eyeBlinkLeft'));   // mirrored
      if (Math.abs(l - r) > 0.5) {
        mix('blink', 0); mix('blinkLeft', l); mix('blinkRight', r);       // a wink
      } else {
        mix('blink', (l + r) / 2); mix('blinkLeft', 0); mix('blinkRight', 0);
      }
      // Your mouth on top of the voice's lip sync: whichever is more open.
      const jaw = clamp01(b('jawOpen') * 1.8);
      em.setValue('aa', Math.max(em.getValue('aa') ?? 0, jaw * fw));
      em.setValue('ou', Math.max(em.getValue('ou') ?? 0, clamp01(b('mouthPucker') * 1.4) * fw));
      em.setValue('oh', Math.max(em.getValue('oh') ?? 0, clamp01(b('mouthFunnel') * 1.6) * fw));
      const smile = clamp01(((b('mouthSmileLeft') + b('mouthSmileRight')) / 2 - 0.15) * 1.6) * 0.7;
      em.setValue('happy', Math.max(em.getValue('happy') ?? 0, smile * fw));
      const surprised = clamp01((b('browInnerUp') + (b('browOuterUpLeft') + b('browOuterUpRight')) / 2 - 0.45) * 1.8);
      em.setValue('surprised', Math.max(em.getValue('surprised') ?? 0, surprised * (1 - smile) * fw));
      const cross = clamp01(((b('browDownLeft') + b('browDownRight')) / 2 - 0.35) * 2);
      em.setValue('angry', Math.max(em.getValue('angry') ?? 0, cross * (1 - smile) * fw));

      // Your eyes: left/right and up/down, mirrored, around where she looks at the camera.
      if (lookTarget) {
        const yaw = (b('eyeLookOutRight') + b('eyeLookInLeft') - b('eyeLookOutLeft') - b('eyeLookInRight')) / 2;
        const pitch = (b('eyeLookUpLeft') + b('eyeLookUpRight') - b('eyeLookDownLeft') - b('eyeLookDownRight')) / 2;
        const p = lookTarget.position;
        p.x += (yaw * -0.9 - p.x) * fw;
        p.y += (pitch * 0.6 - p.y) * fw;
      }
    }

    // Arms, wrists and fingers.
    const pr = rig.pose;
    if (pr) {
      const sw = ease('spine', rig.poseSeen > 0.3 ? 1 : 0, dt);
      // Only a little of your lean and twist: a raised arm drags the
      // shoulder line, which reads as a big twist.
      if (pr.Spine) turn(hum, 'spine', { x: 0, y: pr.Spine.y * 0.15, z: pr.Spine.z * 0.1 }, sw, 0.2);
      for (const side of ['Left', 'Right']) {
        const s = side.toLowerCase();
        const aw = ease(side, rig.armSeen[side] > 0.3 ? 1 : 0, dt, 5, 1.6);
        turn(hum, `${s}UpperArm`, pr[`${side}UpperArm`], aw, 0.45);
        turn(hum, `${s}LowerArm`, pr[`${side}LowerArm`], aw, 0.45);
        const hr = rig.hand[side];
        const hw = ease(`hand${side}`, rig.handSeen[side] > 0.3 ? 1 : 0, dt, 6, 2) * aw;
        if (hr && pr[`${side}Hand`]) {
          const wrist = hr[`${side}Wrist`] || {};
          turn(hum, `${s}Hand`, { x: wrist.x ?? 0, y: wrist.y ?? 0, z: pr[`${side}Hand`].z }, hw, 0.5);
          for (const [from, to] of Object.entries(FINGERS)) {
            turn(hum, `${s}${to}`, hr[`${side}${from}`], hw, 0.5);
          }
        }
      }
    }
  }

  return {
    startCamera, startStream, stopCamera, apply,
    get running() { return running; },
    rig,
    // What it sees, for the panel.
    seen: () => ({ face: own.face > 0.5, left: own.Left > 0.5, right: own.Right > 0.5 }),
  };
}
