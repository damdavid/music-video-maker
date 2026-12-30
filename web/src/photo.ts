const LONG_SIDE = 1568;

/** The photo as a small JPEG: plenty for Claude to look at, and drawing it anew leaves behind where and when it was taken. */
export async function smallPhoto(file: Blob): Promise<Blob> {
  let picture: ImageBitmap;
  try {
    picture = await createImageBitmap(file);
  } catch {
    throw new Error("This browser can't read that picture. Save it as a JPEG or PNG and try again.");
  }
  const scale = Math.min(1, LONG_SIDE / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  const pen = canvas.getContext("2d");
  if (!pen) throw new Error("This browser can't prepare the photo.");
  // JPEG has no transparency; without this a cut-out's background turns black.
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("This browser can't prepare the photo."))), "image/jpeg", 0.9));
}
