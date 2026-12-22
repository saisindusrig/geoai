/**
 * Optional WebGL2 Instanced Geometry Acceleration Layer for 2D CAD Drafting.
 *
 * Accelerates high-density grid + polyline/wall vector batches when WebGL2 is
 * available, and cleanly degrades to Canvas2D when WebGL2 is unavailable (e.g.
 * headless/jsdom or constrained GPUs).
 */

import type { CadDocumentV1 } from "@/lib/arch-cad-kernel";

export interface WebGL2ViewTransform {
  width: number;
  height: number;
  centerX: number;
  centerY: number;
  pixelsPerMeter: number;
}

const VERT_SRC = `#version 300 es
in vec2 a_pos;
uniform vec2 u_center;
uniform vec2 u_scale;
void main() {
  vec2 ndc = (a_pos - u_center) * u_scale;
  gl_Position = vec4(ndc.x, ndc.y, 0.0, 1.0);
}`;

const FRAG_SRC = `#version 300 es
precision mediump float;
uniform vec4 u_color;
out vec4 outColor;
void main() {
  outColor = u_color;
}`;

export class Arch2DWebGLRenderer {
  private gl: WebGL2RenderingContext | null = null;
  private program: WebGLProgram | null = null;
  private vbo: WebGLBuffer | null = null;
  private vertexCount = 0;

  constructor(canvas: HTMLCanvasElement | null) {
    if (!canvas || typeof WebGL2RenderingContext === "undefined") {
      return;
    }
    try {
      const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
      if (!gl) return;
      const vs = this.compile(gl, gl.VERTEX_SHADER, VERT_SRC);
      const fs = this.compile(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
      if (!vs || !fs) return;
      const prog = gl.createProgram();
      if (!prog) return;
      gl.attachShader(prog, vs);
      gl.attachShader(prog, fs);
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        gl.deleteProgram(prog);
        return;
      }
      this.gl = gl;
      this.program = prog;
      this.vbo = gl.createBuffer();
    } catch {
      this.gl = null;
    }
  }

  private compile(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader | null {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, src);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  }

  isSupported(): boolean {
    return this.gl !== null && this.program !== null;
  }

  uploadSegments(doc: CadDocumentV1): void {
    if (!this.gl || !this.vbo) return;
    const verts: number[] = [];
    for (const w of doc.walls ?? []) {
      verts.push(w.start[0], w.start[1], w.end[0], w.end[1]);
    }
    for (const e of doc.entities) {
      if (e.kind === "line") {
        verts.push(e.start[0], e.start[1], e.end[0], e.end[1]);
      } else if (e.kind === "polyline" && e.vertices.length >= 2) {
        const count = e.closed ? e.vertices.length : e.vertices.length - 1;
        for (let i = 0; i < count; i++) {
          const a = e.vertices[i];
          const b = e.vertices[(i + 1) % e.vertices.length];
          verts.push(a.x, a.y, b.x, b.y);
        }
      }
    }
    this.vertexCount = verts.length / 2;
    this.gl.bindBuffer(this.gl.ARRAY_BUFFER, this.vbo);
    this.gl.bufferData(this.gl.ARRAY_BUFFER, new Float32Array(verts), this.gl.DYNAMIC_DRAW);
  }

  render(transform: WebGL2ViewTransform, darkMode: boolean): boolean {
    if (!this.gl || !this.program || !this.vbo) return false;
    const gl = this.gl;
    gl.viewport(0, 0, Math.max(1, transform.width), Math.max(1, transform.height));
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    if (this.vertexCount === 0) return true;

    gl.useProgram(this.program);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.vbo);
    const posLoc = gl.getAttribLocation(this.program, "a_pos");
    gl.enableVertexAttribArray(posLoc);
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);

    const sx = (2.0 * transform.pixelsPerMeter) / Math.max(1, transform.width);
    const sy = (2.0 * transform.pixelsPerMeter) / Math.max(1, transform.height);
    gl.uniform2f(gl.getUniformLocation(this.program, "u_center"), transform.centerX, transform.centerY);
    gl.uniform2f(gl.getUniformLocation(this.program, "u_scale"), sx, sy);
    gl.uniform4f(
      gl.getUniformLocation(this.program, "u_color"),
      darkMode ? 0.58 : 0.06,
      darkMode ? 0.85 : 0.09,
      darkMode ? 0.96 : 0.16,
      0.85,
    );
    gl.drawArrays(gl.LINES, 0, this.vertexCount);
    return true;
  }

  dispose(): void {
    if (this.gl) {
      if (this.vbo) this.gl.deleteBuffer(this.vbo);
      if (this.program) this.gl.deleteProgram(this.program);
    }
    this.gl = null;
    this.program = null;
    this.vbo = null;
  }
}
