const logoutButton=document.getElementById("logout-button");
const dashboardMessage=document.getElementById("dashboard-message");

logoutButton.addEventListener("click",async()=>{
  logoutButton.disabled=true;
  try{
    const response=await fetch("/api/auth/logout",{
      method:"POST",
      headers:{"Content-Type":"application/json","X-CSRF-Token":logoutButton.dataset.csrf},
      body:"{}"
    });
    const result=await response.json();
    if(!response.ok||!result.success)throw new Error(result.message||"Could not sign out.");
    window.location.href="/api/auth/login";
  }catch(error){
    dashboardMessage.textContent=error.message||"Could not sign out.";
    dashboardMessage.className="dashboard-message error";
    logoutButton.disabled=false;
  }
});
