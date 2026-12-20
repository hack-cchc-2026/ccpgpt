// Signo de la marca: una B trazada sobre grilla de plano, con cota. Mismo dibujo que public/favicon.svg.
export function Signo() {
  return (
    <span className="marca__signo" aria-hidden>
      <svg viewBox="0 0 130 130" width="100%" height="100%">
        <rect x="1" y="1" width="128" height="128" rx="30" fill="#14284f" stroke="#35528f" strokeWidth="2" />
        <path d="M26 8V122M52 8V122M78 8V122M104 8V122M8 26H122M8 52H122M8 78H122M8 104H122" stroke="#b9c6de" strokeOpacity=".22" strokeWidth="2" />
        <path d="M30 30V100M24 30H36M24 100H36" stroke="#b9c6de" strokeWidth="4" />
        <path d="M50 100V30H74A17.5 17.5 0 0 1 74 65H50H78A17.5 17.5 0 0 1 78 100H50" fill="none" stroke="#edf0f6" strokeWidth="10" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  )
}
