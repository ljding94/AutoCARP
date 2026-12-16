import AppKit
import WebKit
final class Probe: NSObject, WKNavigationDelegate {
 let destination: String
 let mode: String
 init(_ destination: String, _ mode: String) { self.destination=destination; self.mode=mode }
 func webView(_ view: WKWebView,didFinish navigation: WKNavigation!) { ready(view,60) }
 func ready(_ view: WKWebView,_ attempts:Int) {
  view.evaluateJavaScript("typeof AutoCARPInspector === 'object' && document.querySelectorAll('[data-ac-visual-enhanced]').length === 78") { value,error in
   if value as? Bool == true { self.start(view) }
   else if attempts>0 { DispatchQueue.main.asyncAfter(deadline:.now()+0.1) {self.ready(view,attempts-1)} }
   else { print("Inspector did not boot: \(String(describing:error))");exit(1) }
  }
 }
 func start(_ view: WKWebView) {
  let script="""
  window.probeState={done:false};
  (async()=>{
   const delay=ms=>new Promise(r=>setTimeout(r,ms));
   const manifest=AutoCARPInspector.manifest();
   const errors=[];let checked=0;
   const open=async(a,b)=>{
    AutoCARPInspector.open(a,b);
    await new Promise(resolve=>{
     const ready=()=>[...document.querySelectorAll('.ac-visual-panel')].every(p=>p.getAttribute('aria-busy')!=='true');
     const observer=new MutationObserver(()=>{if(ready()){observer.disconnect();resolve();}});
     observer.observe(document.getElementById('ac-visual-inspector'),{attributes:true,subtree:true,attributeFilter:['aria-busy']});
     if(ready()){observer.disconnect();resolve();}
     setTimeout(()=>{observer.disconnect();resolve();},25000);
    });
    for(const e of document.querySelectorAll('.ac-visual-empty[data-error="true"]'))if(!e.hidden)errors.push(a+': '+e.textContent);
    if(document.querySelector('[aria-busy="true"]'))errors.push(a+': stuck loading');
    checked++;window.probeState.progress=a;window.probeState.checked=checked;
   };
   if('\(mode)'==='all')for(const c of manifest.cases)await open(c.id);
   if('\(mode)'==='interactions'){
    AutoCARPInspector.close();
    const row=document.querySelector('[data-case-path="pi/cell-execute/trial-1/autocarp"]');
    row.querySelector('summary').click();
    if(!document.querySelector('dialog').open)errors.push('Run click did not open popup');
    if(!document.getElementById('ac-visual-pair-header').textContent.includes('Matched pair'))errors.push('Default pair is not matched');
    [...document.querySelectorAll('button')].find(b=>b.textContent==='Compare success / failure').click();
    if(document.querySelectorAll('.ac-visual-badge[data-pass="true"]').length!==1||document.querySelectorAll('.ac-visual-badge[data-pass="false"]').length!==1)errors.push('Success/failure comparison wrong');
    AutoCARPInspector.close();row.querySelector('.ac-visual-raw-toggle').click();
    if(!row.open)errors.push('Raw details inaccessible');
    document.getElementById('outcome').value='false';document.getElementById('outcome').dispatchEvent(new Event('change'));
    if([...document.querySelectorAll('details[data-pass="true"]')].some(e=>!e.hidden))errors.push('Outcome filter failed');
    document.querySelector('.ac-visual-control-button').click();
    await open('controls/pi/incomplete-output/trial-1/autocarp');
    if(!document.querySelector('.ac-visual-empty').textContent.includes('0 complete frames'))errors.push('Control diagnostic lost');
    AutoCARPInspector.close();
   }
   let a='pi/organ-execute/trial-2/autocarp',b='pi/organ-execute/trial-3/autocarp';
   if('\(mode)'==='cell'){a='pi/cell-execute/trial-2/autocarp';b='pi/cell-execute/trial-1/autocarp';}
   if('\(mode)'==='slab'){a='pi/tissue-slab/trial-3/autocarp';b='pi/tissue-slab/trial-3/native';}
   await open(a,b);await delay('\(mode)'==='play'?1600:500);
   if('\(mode)'==='play'&&Number(document.querySelector('.ac-visual-slider').value)<=0)errors.push('Playback did not advance');
   for(const p of document.querySelectorAll('.ac-visual-panel')){
    const button=p.querySelector('.ac-visual-play');if(button.textContent==='Pause')button.click();
    const s=p.querySelector('.ac-visual-slider');s.value=String(Number(s.max)*('\(mode)'==='slab'?.5:1));s.dispatchEvent(new Event('input',{bubbles:true}));
   }
   if('\(mode)'==='interactions'){
    const canvas=document.querySelector('canvas');const before=canvas.toDataURL();
    canvas.dispatchEvent(new WheelEvent('wheel',{deltaY:-100,cancelable:true}));
    if(canvas.toDataURL()===before)errors.push('3D zoom did not change canvas');
    const after=canvas.toDataURL();canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',cancelable:true}));
    if(canvas.toDataURL()===after)errors.push('3D keyboard rotation did not change canvas');
   }
   await delay(200);
   const panels=[...document.querySelectorAll('.ac-visual-panel')];
   const hiddenMissing=panels.map(p=>p.querySelector('.ac-visual-missing').hidden);
   if('\(mode)'!=='cell'&&'\(mode)'!=='slab'&&JSON.stringify(hiddenMissing)!=='[true,false]')errors.push('Missing-frame state incorrect: '+hiddenMissing);
   const root=document.getElementById('ac-visual-inspector');
   if(root.scrollWidth>root.clientWidth+1)errors.push('Dialog horizontal overflow');
   if(document.documentElement.scrollWidth>innerWidth)errors.push('Page horizontal overflow');
   const columns=getComputedStyle(document.getElementById('ac-visual-panels')).gridTemplateColumns;
   window.probeState={done:true,checked,errors:errors.concat(window.browserErrors||[]),enhanced:document.querySelectorAll('[data-ac-visual-enhanced]').length,controls:document.querySelectorAll('.ac-visual-control-button').length,columns,readouts:panels.map(p=>p.querySelector('.ac-visual-time').textContent),missing:hiddenMissing};
  })().catch(e=>{window.probeState={done:true,errors:[String(e)]}});void 0;
  """
  view.evaluateJavaScript(script) {_,error in if let error {print(error);exit(1)};self.poll(view,600)}
 }
 func poll(_ view:WKWebView,_ attempts:Int) {
  view.evaluateJavaScript("JSON.stringify(window.probeState)") {value,error in
   let raw=value as? String ?? "{}"
   let obj=(try? JSONSerialization.jsonObject(with:Data(raw.utf8))) as? [String:Any] ?? [:]
   if obj["done"] as? Bool == true {
    print(raw)
    view.takeSnapshot(with:nil) {image,error in
     if let tiff=image?.tiffRepresentation,let bitmap=NSBitmapImageRep(data:tiff),let png=bitmap.representation(using:.png,properties:[:]){try? png.write(to:URL(fileURLWithPath:self.destination))}
     exit((obj["errors"] as? [String] ?? ["missing errors"]).isEmpty ? 0:1)
    }
   }else if attempts>0{DispatchQueue.main.asyncAfter(deadline:.now()+0.1){self.poll(view,attempts-1)}}else{print(raw);exit(2)}
  }
 }
}
guard CommandLine.arguments.count >= 5 else {
 fputs("Usage: check-webkit URL WIDTH SCREENSHOT MODE [visible]\nModes: all, interactions, organ, cell, slab, play\n",stderr)
 exit(2)
}
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let config=WKWebViewConfiguration()
config.userContentController.addUserScript(WKUserScript(source:"window.browserErrors=[];window.addEventListener('error',e=>browserErrors.push(e.message));window.addEventListener('unhandledrejection',e=>browserErrors.push(String(e.reason)));",injectionTime:.atDocumentStart,forMainFrameOnly:true))
let width=Double(CommandLine.arguments[2])!
let view=WKWebView(frame:NSRect(x:0,y:0,width:width,height:1100),configuration:config)
let window=NSWindow(contentRect:NSRect(x:CommandLine.arguments.count>5 ? 0 : -10000,y:0,width:width,height:1100),styleMask:[.borderless],backing:.buffered,defer:false)
window.contentView=view;window.orderFrontRegardless()
let probe=Probe(CommandLine.arguments[3],CommandLine.arguments[4]);view.navigationDelegate=probe
let url=URL(string:CommandLine.arguments[1])!
if url.isFileURL{view.loadFileURL(url,allowingReadAccessTo:url.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent())}else{view.load(URLRequest(url:url))}
DispatchQueue.main.asyncAfter(deadline:.now()+90){exit(2)}
app.run()
