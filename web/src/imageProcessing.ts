// Tune these together using representative fictional document photos.
export const IMAGE_CONFIG = {
  maxLongEdge: 2500,
  jpegQuality: 0.85,
  qualityLongEdge: 600,
  minLaplacianVariance: 65,
  minMeanBrightness: 70,
};

export interface Quality { brightness: number; blurVariance: number; warnings: string[] }
export async function prepareImage(file: File): Promise<{file: File; quality: Quality | null}> {
  if (file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) return {file: new File([file], 'document.pdf', {type: 'application/pdf'}), quality: null};
  // Both decoders honor EXIF orientation. HTMLImageElement is the Safari fallback.
  let image: ImageBitmap | HTMLImageElement;
  let release = () => {};
  try {
    image = await createImageBitmap(file, {imageOrientation: 'from-image'});
    const bitmap = image;
    release = () => bitmap.close();
  } catch {
    const url = URL.createObjectURL(file);
    const img = new Image();
    try {
      await new Promise<void>((resolve, reject) => {img.onload = () => resolve(); img.onerror = () => reject(new Error('This image could not be opened. Use JPEG, PNG or PDF.')); img.src = url;});
    } catch (error) { URL.revokeObjectURL(url); throw error; }
    image = img; release = () => {img.src = ''; URL.revokeObjectURL(url);};
  }
  try {
    const width = image instanceof HTMLImageElement ? image.naturalWidth : image.width;
    const height = image instanceof HTMLImageElement ? image.naturalHeight : image.height;
    if (!width || !height) throw new Error('This image is empty. Please retake it.');
    const scale = Math.min(1, IMAGE_CONFIG.maxLongEdge / Math.max(width, height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width * scale)); canvas.height = Math.max(1, Math.round(height * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Image processing is unavailable in this browser.');
    ctx.fillStyle = 'white'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    const small = document.createElement('canvas');
    const ratio = Math.min(1, IMAGE_CONFIG.qualityLongEdge / Math.max(canvas.width, canvas.height));
    small.width = Math.max(3, Math.round(canvas.width * ratio)); small.height = Math.max(3, Math.round(canvas.height * ratio));
    const check = small.getContext('2d', {willReadFrequently: true});
    if (!check) throw new Error('Image quality checking is unavailable in this browser.');
    check.drawImage(canvas, 0, 0, small.width, small.height);
    const pixels = check.getImageData(0, 0, small.width, small.height).data;
    const gray = new Float32Array(small.width * small.height);
    let brightness = 0;
    for (let i = 0; i < gray.length; i++) { gray[i] = .299 * pixels[i * 4] + .587 * pixels[i * 4 + 1] + .114 * pixels[i * 4 + 2]; brightness += gray[i]; }
    brightness /= gray.length;
    let sum = 0, squares = 0, count = 0;
    for (let y = 1; y < small.height - 1; y++) for (let x = 1; x < small.width - 1; x++) {
      const i = y * small.width + x;
      const lap = gray[i - 1] + gray[i + 1] + gray[i - small.width] + gray[i + small.width] - 4 * gray[i];
      sum += lap; squares += lap * lap; count++;
    }
    const blurVariance = Math.max(0, squares / count - (sum / count) ** 2);
    const warnings: string[] = [];
    if (brightness < IMAGE_CONFIG.minMeanBrightness) warnings.push('The photo looks dark. Try brighter, even lighting.');
    if (blurVariance < IMAGE_CONFIG.minLaplacianVariance) warnings.push('The photo may be blurry. Hold the phone steady and focus on the text.');
    const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob(b => b ? resolve(b) : reject(new Error('Could not prepare this image. Please retake it.')), 'image/jpeg', IMAGE_CONFIG.jpegQuality));
    return {file: new File([blob], 'capture.jpg', {type: 'image/jpeg'}), quality: {brightness, blurVariance, warnings}};
  } finally { release(); }
}
