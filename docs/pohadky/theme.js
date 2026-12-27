(function(){var k='pohadky-theme',r=document.documentElement,b=document.getElementById('theme');
function cur(){var t=r.getAttribute('data-theme');if(t)return t;return matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'}
function lab(){if(b)b.textContent=cur()==='dark'?'☀ Světlé':'☾ Tmavé'}
try{var s=localStorage.getItem(k);if(s)r.setAttribute('data-theme',s)}catch(e){}
lab();
if(b)b.addEventListener('click',function(){var n=cur()==='dark'?'light':'dark';r.setAttribute('data-theme',n);try{localStorage.setItem(k,n)}catch(e){}lab()});
})();
