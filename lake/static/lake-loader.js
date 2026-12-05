const L_PATH='M240 281 C224 280 216 296 215 323 C214 354 214 379 222 392 C232 430 221 480 221 519 M222 392 C204 399 181 406 158 409 M221 519 C219 540 204 561 188 562 C172 562 164 549 168 534 C172 517 188 514 200 520 C215 526 220 542 235 551';
export function lakeLoader({size='md',mode='indeterminate',progress=0,label='Loading',signature=false}={}){
 const px={sm:16,md:32,lg:96}[size]||32, p=Math.max(0,Math.min(1,Number(progress)||0));
 const root=document.createElement('span');root.className=`lake-loader lake-loader-${size}${mode==='determinate'?' is-determinate':''}${signature?' is-signature':''}`;root.setAttribute('role','status');root.setAttribute('aria-live','polite');root.setAttribute('aria-label',String(label));
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','145 270 150 310');svg.setAttribute('width',String(px));svg.setAttribute('height',String(px));svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
 const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('class','lake-loader-stroke');path.setAttribute('pathLength','1');path.setAttribute('d',L_PATH);if(mode==='determinate')path.setAttribute('stroke-dashoffset',String(1-p));svg.append(path);
 const text=document.createElement('span');text.className='lake-loader-label';text.textContent=String(label);root.append(svg,text);return root;
}
export class LakeLoader extends HTMLElement{
 static observedAttributes=['size','mode','progress','label','signature'];
 connectedCallback(){this.render()}
 attributeChangedCallback(){if(this.isConnected)this.render()}
 render(){const el=lakeLoader({size:this.getAttribute('size')||'md',mode:this.getAttribute('mode')||'indeterminate',progress:this.getAttribute('progress')||0,label:this.getAttribute('label')||'Loading',signature:this.hasAttribute('signature')});this.replaceChildren(...el.childNodes);this.className=el.className;this.setAttribute('role','status');this.setAttribute('aria-live','polite');this.setAttribute('aria-label',el.getAttribute('aria-label'))}
}
if(!customElements.get('lake-loader'))customElements.define('lake-loader',LakeLoader);
