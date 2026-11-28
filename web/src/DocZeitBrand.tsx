/** Lightweight vector rendition of the supplied DocZeit brand. No external assets. */
export function DocZeitBrand({compact=false}:{compact?:boolean}){
  return <div className={`doczeit-brand ${compact?'doczeit-brand-compact':''}`} aria-label="DocZeit — Mehr Zeit für Patienten.">
    <svg className="doczeit-mark" viewBox="0 0 150 160" fill="none" aria-hidden="true">
      <defs><linearGradient id={compact?'doczeit-purple-small':'doczeit-purple'} x1="35" y1="20" x2="110" y2="150" gradientUnits="userSpaceOnUse"><stop stopColor="#501369"/><stop offset=".5" stopColor="#9562a7"/><stop offset="1" stopColor="#48115f"/></linearGradient></defs>
      <path d="M40 17H24C12 17 8 27 8 38v12M8 124v12c0 12 7 17 19 17h13M112 153h13c12 0 17-7 17-19v-12" stroke="#53156c" strokeWidth="6" strokeLinecap="round"/>
      <path d="M56 36H94c27 0 20 22 5 35l-12 10M62 98l-13 12c-17 16-20 27 0 27h49c24 0 16-21 0-33L54 72C33 57 27 36 56 36Z" stroke={`url(#${compact?'doczeit-purple-small':'doczeit-purple'})`} strokeWidth="9" strokeLinecap="round" strokeLinejoin="round"/>
      <path d="M47 53h51c-3 9-14 16-25 23-11-6-22-15-26-23ZM47 132c7-8 17-14 26-18 12 6 22 12 27 18H47Z" fill="#62d5c6"/>
      <path d="M132 7v27m-13-14h27" stroke="#58d3c2" strokeWidth="8" strokeLinecap="round"/>
    </svg><div className="doczeit-wordmark"><span className="doczeit-name">Doc<strong>Zeit</strong></span>{!compact&&<span className="doczeit-tagline" lang="de">Mehr Zeit für Patienten.</span>}</div>
  </div>;
}
