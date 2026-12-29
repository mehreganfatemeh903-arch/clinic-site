(() => {
"use strict";
const root=document.documentElement, reduced=window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const $=(s,scope=document)=>scope.querySelector(s), $$=(s,scope=document)=>[...scope.querySelectorAll(s)];
const fa=n=>String(n).replace(/\d/g,d=>"۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
const setup=cfg=>{
  Object.entries(cfg.copy||{}).forEach(([key,value])=>$$('[data-copy="'+key+'"]').forEach(node=>node.textContent=value));
  const key=cfg.theme.storageKey||"araman-theme";let saved="";
  try{saved=localStorage.getItem(key)||""}catch(_){}
  const apply=theme=>{
    const dark=theme==="dark";root.dataset.theme=dark?"dark":"light";
    const b=$("#theme-toggle");if(b){b.setAttribute("aria-pressed",String(dark));b.setAttribute("aria-label",dark?"فعال‌سازی حالت روشن":"فعال‌سازی حالت تاریک");$(".theme-toggle-icon",b).textContent=dark?"☼":"◐"}
    const meta=$('meta[name="theme-color"]');if(meta)meta.content=dark?"#101C1D":"#123D43";
    try{localStorage.setItem(key,dark?"dark":"light")}catch(_){}
  };
  apply(saved==="dark"||saved==="light"?saved:cfg.theme.default);
  $("#theme-toggle")?.addEventListener("click",()=>apply(root.dataset.theme==="dark"?"light":"dark"));
  const nodes=$$(".reveal");
  if(reduced||!("IntersectionObserver"in window))nodes.forEach(n=>n.classList.add("is-visible"));
  else{
    nodes.forEach((n,i)=>n.style.setProperty("--reveal-delay",(i%5)*cfg.motion.staggerMs+"ms"));
    const io=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add("is-visible");io.unobserve(e.target)}}),{threshold:.14,rootMargin:"0px 0px -36px 0px"});
    nodes.filter(n=>!n.classList.contains("is-visible")).forEach(n=>io.observe(n));
  }
  const animate=(node,target)=>{
    if(reduced){node.textContent=fa(target);return}
    const start=performance.now(),duration=cfg.motion.counterDurationMs;
    const tick=now=>{const p=Math.min(1,(now-start)/duration);node.textContent=fa(Math.round(target*(1-Math.pow(1-p,4))));if(p<1)requestAnimationFrame(tick)};
    requestAnimationFrame(tick);
  };
  $$("[data-counter]").forEach(n=>animate(n,Number(n.dataset.counter)));
  const doctorHost=$("#doctor-showcase"),doctorCount=$('[data-counter-source="doctor-showcase"]');
  if(doctorHost&&doctorCount&&"MutationObserver"in window){
    let previous=-1;const update=()=>{const count=$$(".doctor-card",doctorHost).length;if(count!==previous){previous=count;animate(doctorCount,count)}};
    new MutationObserver(update).observe(doctorHost,{childList:true,subtree:true});update();
  }
  if(!reduced&&window.matchMedia("(pointer: fine)").matches){
    $$(".magnetic").forEach(n=>{
      n.addEventListener("pointermove",e=>{const r=n.getBoundingClientRect();n.style.setProperty("--mag-x",((e.clientX-r.left-r.width/2)*cfg.motion.magneticStrength).toFixed(1)+"px");n.style.setProperty("--mag-y",((e.clientY-r.top-r.height/2)*cfg.motion.magneticStrength).toFixed(1)+"px")});
      n.addEventListener("pointerleave",()=>{n.style.setProperty("--mag-x","0px");n.style.setProperty("--mag-y","0px")});
    });
    const visual=$(".hero-visual"),svg=$('[data-parallax="svg"]');
    if(visual&&svg){
      visual.addEventListener("pointermove",e=>{const r=visual.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;svg.style.setProperty("--parallax-x",(x*cfg.motion.parallaxStrength).toFixed(1)+"px");svg.style.setProperty("--parallax-y",(y*cfg.motion.parallaxStrength).toFixed(1)+"px");svg.style.setProperty("--parallax-rotate",(x*1.2).toFixed(2)+"deg")});
      visual.addEventListener("pointerleave",()=>["--parallax-x","--parallax-y","--parallax-rotate"].forEach(k=>svg.style.setProperty(k,"0")));
    }
    const title=$("[data-interactive-title]");
    if(title){title.addEventListener("pointermove",e=>{const r=title.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;title.style.setProperty("--title-ry",(x*2.2).toFixed(2)+"deg");title.style.setProperty("--title-rx",(-y*1.8).toFixed(2)+"deg")});title.addEventListener("pointerleave",()=>{title.style.setProperty("--title-ry","0deg");title.style.setProperty("--title-rx","0deg")})}
  }
  const bar=$("#bar"),labels=["انتخاب پزشک","نوع ویزیت","روز و ساعت","مشخصات بیمار"];
  if(bar&&"MutationObserver"in window){
    const update=()=>{const current=Number(bar.getAttribute("aria-valuenow")||1)-1;$$("span",bar).forEach((n,i)=>{n.dataset.step=fa(i+1);n.dataset.label=labels[i];n.classList.toggle("current",i===current);n.setAttribute("aria-label","مرحله "+fa(i+1)+": "+labels[i])})};
    // Only the progress value drives this update. Observing child attributes
    // here would observe our own aria-label writes and create an endless loop.
    new MutationObserver(update).observe(bar,{attributes:true,attributeFilter:["aria-valuenow"]});update();
  }
};
fetch("/static/booking/design-content.json",{credentials:"same-origin"}).then(r=>{if(!r.ok)throw Error("config");return r.json()}).then(setup).catch(()=>{
  const b=$("#theme-toggle");if(b)b.addEventListener("click",()=>{const dark=root.dataset.theme!=="dark";root.dataset.theme=dark?"dark":"light";b.setAttribute("aria-pressed",String(dark))});
  $$(".reveal").forEach(n=>n.classList.add("is-visible"));
});
})();