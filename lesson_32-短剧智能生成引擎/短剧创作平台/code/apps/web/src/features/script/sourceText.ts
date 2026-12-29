export const MAX_SOURCE_LENGTH = 30_000;

const SOURCE_FILE_EXTENSIONS = new Set(['txt', 'md', 'markdown', 'docx']);
const WORD_NAMESPACE =
  'http://schemas.openxmlformats.org/wordprocessingml/2006/main';

interface ZipEntry {
  name: string;
  compressionMethod: number;
  compressedSize: number;
  localHeaderOffset: number;
}

interface DecompressionStreamConstructor {
  new (format: 'deflate-raw'): TransformStream<Uint8Array, Uint8Array>;
}

function fileExtension(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : '';
}

function findEndOfCentralDirectory(view: DataView): number | null {
  const minimumOffset = Math.max(0, view.byteLength - 65_557);
  for (let offset = view.byteLength - 22; offset >= minimumOffset; offset -= 1) {
    if (view.getUint32(offset, true) === 0x06054b50) {
      return offset;
    }
  }
  return null;
}

function listZipEntries(buffer: ArrayBuffer): ZipEntry[] {
  if (buffer.byteLength < 22) {
    throw new Error('docx 文件不完整，无法读取正文。');
  }
  const view = new DataView(buffer);
  const eocdOffset = findEndOfCentralDirectory(view);
  if (eocdOffset === null) {
    throw new Error('docx 文件结构无法识别，请确认文件未损坏。');
  }
  const entryCount = view.getUint16(eocdOffset + 10, true);
  let offset = view.getUint32(eocdOffset + 16, true);
  const decoder = new TextDecoder('utf-8');
  const entries: ZipEntry[] = [];

  for (let index = 0; index < entryCount; index += 1) {
    if (
      offset + 46 > view.byteLength ||
      view.getUint32(offset, true) !== 0x02014b50
    ) {
      break;
    }
    const nameLength = view.getUint16(offset + 28, true);
    const extraLength = view.getUint16(offset + 30, true);
    const commentLength = view.getUint16(offset + 32, true);
    const nameStart = offset + 46;
    if (nameStart + nameLength > view.byteLength) {
      break;
    }
    const name = decoder.decode(
      new Uint8Array(buffer, nameStart, nameLength),
    );
    entries.push({
      name,
      compressionMethod: view.getUint16(offset + 10, true),
      compressedSize: view.getUint32(offset + 20, true),
      localHeaderOffset: view.getUint32(offset + 42, true),
    });
    offset += 46 + nameLength + extraLength + commentLength;
  }
  return entries;
}

async function inflateRaw(data: Uint8Array): Promise<Uint8Array> {
  const DecompressionCtor = (
    globalThis as { DecompressionStream?: DecompressionStreamConstructor }
  ).DecompressionStream;
  if (!DecompressionCtor) {
    throw new Error('当前浏览器无法解压 docx，请粘贴正文后再试。');
  }
  const copy = new Uint8Array(data.byteLength);
  copy.set(data);
  const stream = new Blob([copy.buffer])
    .stream()
    .pipeThrough(new DecompressionCtor('deflate-raw'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function readDocxText(buffer: ArrayBuffer): Promise<string> {
  const view = new DataView(buffer);
  const entries = listZipEntries(buffer);
  const documentEntry = entries.find((entry) => entry.name === 'word/document.xml');
  if (!documentEntry) {
    throw new Error('docx 中没有找到正文内容。');
  }
  const localOffset = documentEntry.localHeaderOffset;
  if (
    localOffset + 30 > view.byteLength ||
    view.getUint32(localOffset, true) !== 0x04034b50
  ) {
    throw new Error('docx 文件结构异常，无法读取正文。');
  }
  const localNameLength = view.getUint16(localOffset + 26, true);
  const localExtraLength = view.getUint16(localOffset + 28, true);
  const dataStart = localOffset + 30 + localNameLength + localExtraLength;
  const dataEnd = dataStart + documentEntry.compressedSize;
  if (dataEnd > buffer.byteLength) {
    throw new Error('docx 正文数据不完整。');
  }

  const compressed = new Uint8Array(
    buffer.slice(dataStart, dataEnd),
  );
  let xmlBytes: Uint8Array;
  if (documentEntry.compressionMethod === 0) {
    xmlBytes = compressed;
  } else if (documentEntry.compressionMethod === 8) {
    xmlBytes = await inflateRaw(compressed);
  } else {
    throw new Error('docx 使用了暂不支持的压缩格式。');
  }

  const xml = new TextDecoder('utf-8').decode(xmlBytes);
  const document = new DOMParser().parseFromString(xml, 'application/xml');
  if (document.getElementsByTagName('parsererror').length > 0) {
    throw new Error('docx 正文解析失败，请确认文件未损坏。');
  }
  const paragraphs = Array.from(
    document.getElementsByTagNameNS(WORD_NAMESPACE, 'p'),
  );
  const lines = paragraphs.map((paragraph) =>
    Array.from(paragraph.getElementsByTagNameNS(WORD_NAMESPACE, 't'))
      .map((node) => node.textContent ?? '')
      .join('')
      .trim(),
  );
  return lines.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

export async function readSourceTextFile(file: File): Promise<string> {
  const extension = fileExtension(file.name);
  if (!SOURCE_FILE_EXTENSIONS.has(extension)) {
    throw new Error('仅支持上传 txt、md 或 docx 文件。');
  }
  if (file.size > 20 * 1024 * 1024) {
    throw new Error('文件过大，无法在浏览器中读取。');
  }

  let text: string;
  if (extension === 'docx') {
    text = await readDocxText(await file.arrayBuffer());
  } else {
    text = await file.text();
  }

  const normalized = text.replace(/^\uFEFF/, '').trim();
  if (!normalized) {
    throw new Error('文件内容为空，请检查后再试。');
  }
  return normalized;
}
