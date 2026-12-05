"""Neutral service-shared actor logits for E79. No simulator, forecast labels or planner imports."""
import math
import torch
from torch import nn

class ServiceSharedActionHead(nn.Module):
    """226 causal input slots -> HOLD + ten (DOWN, UP) pairs in canonical CI order."""
    def __init__(self):
        super().__init__()
        # The global branch preserves every E78 input; no service is privileged.
        self.global_encoder=nn.Sequential(nn.Linear(226,128),nn.Tanh(),nn.Linear(128,64),nn.Tanh())
        self.local_encoder=nn.Sequential(nn.Linear(32,32),nn.Tanh())
        self.shared_body=nn.Sequential(nn.Linear(96,64),nn.Tanh())
        self.shared_output=nn.Linear(64,2)
        self.hold_output=nn.Linear(64,1)
        self.register_buffer('service_identity',torch.eye(10),persistent=True)
        for m in self.modules():
            if isinstance(m,nn.Linear):
                nn.init.orthogonal_(m.weight,gain=math.sqrt(2));nn.init.zeros_(m.bias)
        for m in (self.shared_output,self.hold_output):nn.init.orthogonal_(m.weight,gain=.01)
    def forward(self,x):
        assert x.ndim==2 and x.shape[-1]==226
        b=x.shape[0];op=x[:,:60].reshape(b,10,6);fc=x[:,65:105].reshape(b,10,4)
        hist=x[:,105:225].reshape(b,6,10,2).permute(0,2,1,3).reshape(b,10,12)
        ident=self.service_identity.to(dtype=x.dtype).unsqueeze(0).expand(b,-1,-1)
        loc=self.local_encoder(torch.cat((op,fc,hist,ident),dim=-1))
        g=self.global_encoder(x);ctx=g.unsqueeze(1).expand(-1,10,-1)
        pair=self.shared_output(self.shared_body(torch.cat((loc,ctx),dim=-1)))
        return torch.cat((self.hold_output(g),pair.reshape(b,20)),dim=1)

from sb3_contrib.common.maskable.policies import MaskableActorCriticPolicy

class ServiceSharedMaskablePolicy(MaskableActorCriticPolicy):
    def _build(self, lr_schedule):
        # Use SB3's standard identity actor extractor and unchanged two-layer critic.
        super()._build(lr_schedule)
        assert self.mlp_extractor.latent_dim_pi==226 and self.mlp_extractor.latent_dim_vf==128
        self.action_net=ServiceSharedActionHead().to(self.device)
        # The old linear head is removed. Rebuild optimizer over current parameters only.
        self.optimizer=self.optimizer_class(self.parameters(),lr=lr_schedule(1),**self.optimizer_kwargs)
