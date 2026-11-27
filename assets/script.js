(function(){
  var d=document, b=d.body;
  var mb=d.querySelector('.menu-btn');
  if(mb){mb.addEventListener('click',function(){var o=b.classList.toggle('nav-open');mb.setAttribute('aria-expanded',o?'true':'false');});}
  var items=[].slice.call(d.querySelectorAll('.has-sub'));
  function closeAll(except){items.forEach(function(it){if(it!==except){it.classList.remove('open');var bt=it.querySelector('button');bt&&bt.setAttribute('aria-expanded','false');}});}
  items.forEach(function(it){
    var bt=it.querySelector('button');
    bt.addEventListener('click',function(e){e.stopPropagation();var o=!it.classList.contains('open');closeAll(it);it.classList.toggle('open',o);bt.setAttribute('aria-expanded',o?'true':'false');});
  });
  d.addEventListener('click',function(e){if(!e.target.closest('.has-sub'))closeAll();});
  d.addEventListener('keydown',function(e){if(e.key==='Escape'){closeAll();if(b.classList.contains('nav-open')){b.classList.remove('nav-open');mb&&mb.setAttribute('aria-expanded','false');}}});
  // 404: offer the same path on the live site
  var ll=d.getElementById('live-link'); if(ll){ll.href='https://gavinbryars.com'+location.pathname;ll.textContent='gavinbryars.com'+location.pathname;}
  // search
  var q=d.getElementById('q');
  if(q){
    var res=d.getElementById('search-res'), cnt=d.getElementById('search-count');
    var root=location.pathname.replace(/search\/?(index\.html)?$/,'');
    function norm(s){return (s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');}
    function run(){
      var idx=window.GB_INDEX||[]; var t=norm(q.value).trim(); res.innerHTML='';
      if(!t){cnt.textContent='';return;}
      var words=t.split(/\s+/);
      var hits=idx.filter(function(r){var n=norm(r[0]+' '+r[2]+' '+r[3]+' '+(r[4]||''));return words.every(function(w){return n.indexOf(w)>-1;});});
      var tw=function(r){var n=norm(r[0]);return words.every(function(w){return n.indexOf(w)>-1;})?0:1;};hits.sort(function(a,b){return tw(a)-tw(b);});
      cnt.textContent=hits.length+(hits.length===1?' result':' results');
      hits.slice(0,80).forEach(function(r){
        var li=d.createElement('li'),a=d.createElement('a');a.href=root+r[1];
        var dd=d.createElement('span');dd.className='jl-d';dd.textContent=[r[2],r[3]].filter(Boolean).join(' · ');
        var bb=d.createElement('span');bb.className='jl-b';var tt=d.createElement('span');tt.className='jl-t';tt.textContent=r[0];bb.appendChild(tt);
        a.appendChild(dd);a.appendChild(bb);li.appendChild(a);res.appendChild(li);
      });
    }
    q.addEventListener('input',run);var fm=q.form;fm&&fm.addEventListener('submit',function(e){e.preventDefault();run();});
    var p=new URLSearchParams(location.search).get('q'); if(p){q.value=p;}
    setTimeout(run,50); q.focus();
  }
  // click-to-load video (YouTube / Vimeo): the player loads only when asked
  [].slice.call(d.querySelectorAll('.vlite')).forEach(function(v){
    function go(){if(v.querySelector('iframe'))return;var f=d.createElement('iframe');f.src=v.getAttribute('data-src');f.title=v.getAttribute('data-title')||'Video';f.allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen';f.allowFullscreen=true;v.innerHTML='';v.appendChild(f);}
    v.addEventListener('click',go);var bt=v.querySelector('button');bt&&bt.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();go();}});
  });
  // events: anything whose last day has passed moves to Past events, even if the site hasn't been rebuilt
  var up=d.getElementById('ev-up'), pn=d.getElementById('ev-past-new');
  if(up&&pn){var t=new Date(),td=t.getFullYear()+'-'+String(t.getMonth()+1).padStart(2,'0')+'-'+String(t.getDate()).padStart(2,'0');
    var moved=[].slice.call(up.querySelectorAll('li[data-last]')).filter(function(li){return li.getAttribute('data-last')<td;});
    moved.reverse().forEach(function(li){pn.appendChild(li);});
    if(!up.querySelector('li')){var e=d.createElement('li');e.className='meta';e.textContent='Nothing announced just now.';up.appendChild(e);}}
  // works: sort by year or title
  var ws=d.querySelector('.wsort');
  if(ws){var wl=d.querySelector('.wlist'),wf=d.querySelector('.wflat'),jp=d.querySelector('.jump');
    var items=[].slice.call(wf.children), yrs=[].slice.call(wl.children);
    ws.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;var m=b.getAttribute('data-sort');
      [].slice.call(ws.querySelectorAll('button')).forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false');});
      if(m==='new'||m==='old'){wf.hidden=true;wl.hidden=false;if(jp)jp.hidden=false;var ys=yrs.slice();var unk=ys.filter(function(y){return !y.id&&/not known/.test(y.textContent.slice(0,40));});
        ys=ys.filter(function(y){return unk.indexOf(y)<0;});if(m==='old')ys.reverse();ys.concat(unk).forEach(function(y){wl.appendChild(y);});}
      else{wl.hidden=true;wf.hidden=false;if(jp)jp.hidden=true;items.sort(function(a,b){var x=a.getAttribute('data-t'),y=b.getAttribute('data-t');return m==='az'?x.localeCompare(y):y.localeCompare(x);}).forEach(function(li){wf.appendChild(li);});}
    });}
})();
