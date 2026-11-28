const paths={
  settings:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm-2-5h4l.5 3 2 .9 2.5-1.4 2 3.5-2.2 1.8v2.4l2.2 1.8-2 3.5-2.5-1.4-2 .9-.5 3h-4l-.5-3-2-.9L5 19.5 3 16l2.2-1.8v-2.4L3 10l2-3.5L7.5 8l2-.9L10 3Z',
  home:'m3 10 9-7 9 7v11h-7v-7h-4v7H3V10Z',
  check:'m5 12 4 4L19 6',plus:'M12 5v14M5 12h14',edit:'m16 3 5 5-12 12H4v-5L16 3Zm-2 2 5 5',
  source:'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8L14 2Zm0 0v6h6M8 13h8M8 17h5',
  camera:'M4 6h4l2-3h4l2 3h4v14H4V6Zm12 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  upload:'M12 16V3m-4 4 4-4 4 4M4 15v6h16v-6',arrow:'M5 12h14m-6-6 6 6-6 6',
  info:'M12 8h.01M12 11v6m9-5a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  close:'m6 6 12 12M6 18 18 6',lock:'M6 10h12v11H6V10Zm3 0V6a3 3 0 0 1 6 0v4',
  diagnosis:'M8 4H5v7a7 7 0 0 0 14 0V4h-3M8 2v4M16 2v4M12 18v3',
  pill:'m8 4 12 12m-5-13a6 6 0 0 1 8 8L11 23a6 6 0 0 1-8-8L15 3Z',
  trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
  up:'m6 14 6-6 6 6',down:'m6 10 6 6 6-6',spinner:'M21 12a9 9 0 1 1-9-9',
} as const;
export function Icon({name,size=17,className=''}:{name:keyof typeof paths;size?:number;className?:string}){
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className}><path d={paths[name]}/></svg>;
}
