import { useEffect, useRef, useState } from "react";

/** Sign with a finger (or mouse). Calls onChange with a PNG data URL, or null when cleared. */
export default function SignaturePad({ onChange }: { onChange: (png: string | null) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const [empty, setEmpty] = useState(true);

  useEffect(() => {
    const c = ref.current!;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    c.width = c.offsetWidth * ratio;
    c.height = c.offsetHeight * ratio;
    const g = c.getContext("2d")!;
    g.scale(ratio, ratio);
    g.lineWidth = 2.4;
    g.lineCap = "round";
    g.lineJoin = "round";
    g.strokeStyle = "#0c1f2b";
  }, []);

  const pos = (e: React.PointerEvent) => {
    const r = ref.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top] as const;
  };

  function down(e: React.PointerEvent) {
    drawing.current = true;
    ref.current!.setPointerCapture(e.pointerId);
    const g = ref.current!.getContext("2d")!;
    const [x, y] = pos(e);
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + 0.1, y + 0.1);
    g.stroke();
  }
  function move(e: React.PointerEvent) {
    if (!drawing.current) return;
    const g = ref.current!.getContext("2d")!;
    const [x, y] = pos(e);
    g.lineTo(x, y);
    g.stroke();
  }
  function up() {
    if (!drawing.current) return;
    drawing.current = false;
    setEmpty(false);
    onChange(ref.current!.toDataURL("image/png"));
  }
  function clear() {
    const c = ref.current!;
    c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
    setEmpty(true);
    onChange(null);
  }

  return (
    <div>
      <div className="relative rounded-lg border-2 border-dashed border-[#b7bdb9] bg-white">
        <canvas ref={ref} aria-label="Sign here" className="block h-[150px] w-full touch-none"
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} />
        {empty && <span className="pointer-events-none absolute inset-0 flex items-center justify-center text-muted">Sign here with your finger</span>}
        <span aria-hidden className="pointer-events-none absolute inset-x-6 bottom-8 border-b border-[#d8dcd7]" />
      </div>
      {!empty && <button type="button" onClick={clear} className="mt-1.5 text-sm font-semibold text-muted">Clear and sign again</button>}
    </div>
  );
}
