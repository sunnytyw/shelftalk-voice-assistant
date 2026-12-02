/* Optional English command recognizer and eSpeak renderer; see scripts/fetch_voice.py. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const dir = path.join(__dirname, "..", ".voice");
const [mode, source, target, rate] = process.argv.slice(2);
const context = {require, process, __dirname:dir, console, setTimeout, clearTimeout, Buffer, WebAssembly};
vm.createContext(context);
if (mode === "speak") {
  vm.runInContext(fs.readFileSync(path.join(dir,"speakGenerator.js"),"utf8"),context);
  const wav = context.generateSpeech(source,{speed:Number(rate || 172)});
  fs.writeFileSync(target,Buffer.from(wav));
} else {
  const phones = {
    find:"F AY N D",show:"SH OW",compare:"K AH M P EH R",a:"AH",me:"M IY",
    penguin:"P EH NG G W IH N",poodle:"P UW D AH L",snake:"S N EY K",
    plush:"P L AH SH",puzzles:"P AH Z AH L Z",puzzle:"P AH Z AH L",jigsaw:"JH IH G S AO",
    toy:"T OY",toys:"T OY Z",games:"G EY M Z",card:"K AA R D",two:"T UW",
    under:"AH N D ER",fifteen:"F IH F T IY N",fifty:"F IH F T IY",ten:"T EH N",
    twenty:"T W EH N T IY",five:"F AY V",dollars:"D AA L ER Z"
  };
  // This grammar describes composable commands. No expected transcript is read at inference.
  const stages=[["find","show","compare"],["","a","me","two"],["","penguin","poodle","snake","jigsaw","card"],
                ["plush","puzzle","puzzles","games","toys","toy"],["under"],["five","ten","fifteen","twenty","fifty"],["dollars"]];
  const recognize=()=>{
    const M=context.Module;
    const config=new M.Config(), rec=new M.Recognizer(config), words=new M.VectorWords();
    Object.entries(phones).forEach(([w,p])=>words.push_back([w.toUpperCase(),p]));
    rec.addWords(words);
    const trans=new M.VectorTransitions(), ids=new M.Integers();
    stages.forEach((opts,i)=>opts.forEach(w=>trans.push_back({from:i,to:i+1,logp:0,word:w.toUpperCase()})));
    trans.push_back({from:4,to:7,logp:0,word:""});
    rec.addGrammar(ids,{start:0,end:7,numStates:8,transitions:trans});
    rec.switchSearch(ids.get(0)); rec.start();
    const raw=fs.readFileSync(source), samples=new M.AudioBuffer();
    for(let i=0;i<raw.length-1;i+=2) samples.push_back(raw.readInt16LE(i));
    rec.process(samples); rec.stop();
    const seg=new M.Segmentation(); rec.getHypseg(seg);
    const segments=[];
    for(let i=0;i<seg.size();i++) {
      const s=seg.get(i);
      if(/^[a-z]+$/i.test(s.word)) segments.push({text:s.word.toLowerCase(),start:s.start/100,end:(s.end+1)/100});
    }
    fs.writeFileSync(target,JSON.stringify({text:rec.getHyp().toLowerCase().trim(),segments}));
    [seg,samples,ids,trans,words,rec,config].forEach(x=>x.delete());
  };
  context.Module={wasmBinary:fs.readFileSync(path.join(dir,"pocketsphinx.wasm")),
                  print:()=>{},printErr:()=>{},onRuntimeInitialized:recognize};
  vm.runInContext(fs.readFileSync(path.join(dir,"pocketsphinx.js"),"utf8"),context);
}
