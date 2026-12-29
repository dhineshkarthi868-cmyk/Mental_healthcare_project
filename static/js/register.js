const form=document.getElementById("register-form"),message=document.getElementById("auth-message"),password=document.getElementById("password"),strength=document.getElementById("strength-bar"),strengthText=document.getElementById("strength-text");
function showMessage(text,type="error"){message.textContent=text;message.className=`auth-message ${type}`}
function startRegistrationCooldown(seconds){
  const button=form.querySelector("button[type=submit]");
  const label=button.querySelector("span");
  let remaining=seconds;
  button.disabled=true;
  label.textContent=`Try again in ${remaining}s`;
  const timer=window.setInterval(()=>{
    remaining-=1;
    if(remaining<=0){
      window.clearInterval(timer);
      button.disabled=false;
      label.textContent="Create account";
      return;
    }
    label.textContent=`Try again in ${remaining}s`;
  },1000);
}
password.addEventListener("input",()=>{const v=password.value;let score=0;if(v.length>=10)score++;if(/[a-z]/.test(v)&&/[A-Z]/.test(v))score++;if(/\d/.test(v))score++;if(/[^A-Za-z0-9]/.test(v))score++;const labels=["Weak","Fair","Good","Strong","Very strong"],colors=["#ef4444","#FBBF24","#22D3EE","#34D399","#34D399"];strength.style.width=`${Math.min(score*25,100)}%`;strength.style.background=colors[score];strengthText.textContent=v?labels[score]:""});
document.querySelectorAll("[data-toggle-password]").forEach(button=>button.addEventListener("click",()=>{const input=document.getElementById(button.dataset.togglePassword);input.type=input.type==="password"?"text":"password"}));
form.addEventListener("submit",async event=>{
  event.preventDefault();
  const button=form.querySelector("button[type=submit]");
  button.classList.add("loading");
  button.disabled=true;
  const data=Object.fromEntries(new FormData(form));
  data.csrf_token=form.dataset.csrf;
  try{
    const response=await fetch("/api/auth/register",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":form.dataset.csrf},body:JSON.stringify(data)});
    const result=await response.json();
    showMessage(result.message,response.ok?"success":"error");
    if(response.status===429){
      startRegistrationCooldown(result.retry_after||60);
    }
    if(response.ok)window.setTimeout(()=>location.href="/api/auth/verify-email",700);
  }catch(error){
    showMessage("Unable to connect. Please try again.");
    button.disabled=false;
  }finally{
    button.classList.remove("loading");
    if(!button.disabled)button.disabled=false;
  }
});
