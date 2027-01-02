// This worker has no external network access. Return observations, never face geometry.
import { FaceLandmarker, FilesetResolver } from '/camera/vision_bundle.mjs';

const files = await FilesetResolver.forVisionTasks(new URL('/camera', self.location).href, true);
const detector = await FaceLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: '/camera/face_landmarker.task', delegate: 'CPU' },
    runningMode: 'VIDEO', numFaces: 2, outputFaceBlendshapes: true
});

self.onmessage = ({ data: frame }) => {
    try {
        const { faceLandmarks, faceBlendshapes } = detector.detectForVideo(frame, performance.now());
        if (faceLandmarks.length !== 1) {
            self.postMessage({ count: faceLandmarks.length });
            return;
        }
        const face = faceLandmarks[0];
        const left = face[33], right = face[263];
        const eyes = faceBlendshapes[0].categories.filter(c => ['eyeBlinkLeft', 'eyeBlinkRight'].includes(c.categoryName));
        const x = (face[234].x + face[454].x) / 2;
        const y = (face[10].y + face[152].y) / 2;
        self.postMessage({
            count: 1, x, y, height: face[152].y - face[10].y,
            tilt: Math.atan2((right.y - left.y) * frame.height, (right.x - left.x) * frame.width),
            blink: eyes.length === 2 ? Math.min(...eyes.map(c => c.score)) : null
        });
    } finally {
        frame.close();
    }
};
self.postMessage({ ready: true });
