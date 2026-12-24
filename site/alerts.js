self.addEventListener("push",event=>{
 const id=event.data?.json()?.id;
 if(!/^[a-f0-9]{24}$/.test(id))return;
 event.waitUntil(self.registration.showNotification("Dubai Trade Agent",{
  body:"Your sourcing update is ready. Open your private inbox.",tag:"sourcing-"+id,icon:"/mark.svg"
 }));
});
self.addEventListener("notificationclick",event=>{
 event.notification.close();
 event.waitUntil(self.clients.openWindow("/requests#inbox"));
});
