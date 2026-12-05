'use client';
import RestartTraining from '@/app/training/RestartTraining';
import { api, ApiError, type Entity } from '@/lib/api';
import { restoreTrainingCopy, trainingCopyStorage } from '@/lib/training-copy';

export function OperationsTrainingRestart({user}:{user:Entity}) {
  if(process.env.NEXT_PUBLIC_TRAINING_MODE!=='true')return null;
  return <RestartTraining name={user.name || 'Your practice account'} onRestart={async()=>{
    const id=String(user.id || user.email);
    const before=trainingCopyStorage(localStorage,id);
    try {
      const profile=await api.restartTraining(before);
      restoreTrainingCopy(localStorage,id,profile);
    } catch(error) {
      if(!(error instanceof ApiError) || error.status!==404)throw error;
      localStorage.setItem('ho-training-before-restart-v1:'+id+':'+crypto.randomUUID(),JSON.stringify(before));
      for(const key of Object.keys(before))localStorage.removeItem(key);
    }
    for(const key of Object.keys(trainingCopyStorage(sessionStorage,id)))sessionStorage.removeItem(key);
  }}/>;
}
