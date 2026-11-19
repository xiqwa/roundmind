import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { MeshoptSimplifier } from 'meshoptimizer';

const source = process.argv[2] ?? fileURLToPath(new URL('./assets/de_inferno.mesh', import.meta.url));
const output = process.argv[3] ?? fileURLToPath(new URL('./assets/de_inferno.preview.mesh', import.meta.url));
const file = readFileSync(source);
const headerSize = 16;
if (file.length < headerSize || file.toString('ascii', 0, 4) !== 'AWMH' || file.readUInt32LE(4) !== 1) {
  throw new Error('Invalid Inferno mesh header');
}
const vertices = file.readUInt32LE(8);
const faces = file.readUInt32LE(12);
if (!vertices || !faces || file.length !== headerSize + 12 * (vertices + faces)) {
  throw new Error('Invalid Inferno mesh size');
}

await MeshoptSimplifier.ready;
const data = file.byteOffset + headerSize;
const positions = new Float32Array(file.buffer, data, vertices * 3);
const indices = new Uint32Array(file.buffer, data + vertices * 12, faces * 3);
const target = Math.floor(faces * .25) * 3;
const [mesh, error] = MeshoptSimplifier.simplify(indices, positions, 3, target, 6, ['LockBorder', 'ErrorAbsolute']);
const [remap, count] = MeshoptSimplifier.compactMesh(mesh);
const compacted = new Float32Array(count * 3);
for (let vertex = 0; vertex < vertices; vertex++) {
  const index = remap[vertex];
  if (index < count) compacted.set(positions.subarray(vertex * 3, vertex * 3 + 3), index * 3);
}

const header = Buffer.alloc(headerSize);
header.write('AWMH');
header.writeUInt32LE(1, 4);
header.writeUInt32LE(count, 8);
header.writeUInt32LE(mesh.length / 3, 12);
const temporary = `${output}.${process.pid}.tmp`;
writeFileSync(temporary, Buffer.concat([
  header, Buffer.from(compacted.buffer), Buffer.from(mesh.buffer, mesh.byteOffset, mesh.byteLength),
]));
renameSync(temporary, output);
console.log(`${faces} → ${mesh.length / 3} preview triangles, error estimate ${error.toFixed(2)} units`);
