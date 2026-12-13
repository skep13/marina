const photoTypes = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);
const documentTypes = new Set(['pdf', 'docx', 'rtf']);
const maxTextBytes = 96_000;
const maxImageBytes = 6_000_000;
const maxItems = 20;
const bytes = (text) => new TextEncoder().encode(text).length;

function dataURL(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('The file could not be read.'));
    reader.readAsDataURL(file);
  });
}

export async function readAttachments(files, current, invoke) {
  const path = (file) => file.webkitRelativePath || file.name;
  const clean = (file) => !path(file).split('/').some((name) => name.startsWith('.'));
  const choices = Array.from(files).filter(clean);
  const next = [];
  const errors = [];
  let textBytes = current.filter((item) => item.kind === 'text').reduce((sum, item) => sum + bytes(item.data), 0);
  let imageBytes = current.filter((item) => item.kind === 'image').reduce((sum, item) => sum + item.data.length, 0);
  for (const file of choices) {
    if (current.length + next.length >= maxItems) {
      errors.push('A message can have up to 20 attachments.');
      break;
    }
    const name = path(file).slice(0, 240);
    try {
      if (!file.size) continue;
      if (photoTypes.has(file.type)) {
        if (imageBytes + Math.ceil(file.size * 4 / 3) > maxImageBytes) {
          throw new Error('Images exceed the combined 4.5 MB limit.');
        }
        const data = await dataURL(file);
        imageBytes += data.length;
        next.push({ name, kind: 'image', data });
        continue;
      }
      const extension = file.name.split('.').pop().toLowerCase();
      let data;
      if (documentTypes.has(extension)) {
        if (file.size > 8_000_000) throw new Error('Documents must be under 8 MB.');
        const encoded = await dataURL(file);
        data = await invoke('extract_document', { format: extension, encoded: encoded.split(',')[1] });
      } else {
        if (file.size + textBytes > maxTextBytes) throw new Error('Text attachments exceed the combined 96 KB limit.');
        data = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer());
        if (/\x00/.test(data)) throw new Error('This file format is unsupported.');
      }
      const size = bytes(data);
      if (size + textBytes > maxTextBytes) throw new Error('Text attachments exceed the combined 96 KB limit.');
      if (!data.trim()) throw new Error('No readable text was found.');
      textBytes += size;
      next.push({ name, kind: 'text', data });
    } catch (error) {
      errors.push(name + ' · ' + (error.message || String(error)));
    }
  }
  return { next, errors };
}
