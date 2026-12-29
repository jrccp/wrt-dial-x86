/* Read-only RTM_GETTFILTER probe for installed eBPF classifier on a link.
 * Statically built for isolated R25 guest which lacks tc. No kernel writes. */
#include <errno.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/pkt_sched.h>
#include <linux/pkt_cls.h>
#include <net/if.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
int main(int argc,char **argv) {
    if(argc!=3 || (strcmp(argv[2],"ingress") && strcmp(argv[2],"egress")))return 2;
    unsigned idx=if_nametoindex(argv[1]); if(!idx){perror("if_nametoindex");return 3;}
    int fd=socket(AF_NETLINK,SOCK_RAW,NETLINK_ROUTE);if(fd<0){perror("socket");return 3;}
    struct sockaddr_nl addr={.nl_family=AF_NETLINK};
    if(bind(fd,(struct sockaddr*)&addr,sizeof addr)){perror("bind");return 3;}
    struct {struct nlmsghdr h;struct tcmsg t;} q={0};
    q.h.nlmsg_len=NLMSG_LENGTH(sizeof q.t);q.h.nlmsg_type=RTM_GETTFILTER;
    q.h.nlmsg_flags=NLM_F_REQUEST|NLM_F_DUMP;q.h.nlmsg_seq=1;
    q.t.tcm_family=AF_UNSPEC;q.t.tcm_ifindex=(int)idx;
    q.t.tcm_parent=TC_H_MAKE(TC_H_CLSACT,!strcmp(argv[2],"ingress")?TC_H_MIN_INGRESS:TC_H_MIN_EGRESS);
    if(sendto(fd,&q,q.h.nlmsg_len,0,(struct sockaddr*)&addr,sizeof addr)<0){perror("sendto");return 4;}
    int found=0;
    for(;;){
        char buf[65536];ssize_t nr=recv(fd,buf,sizeof buf,0);
        if(nr<=0){perror("recv");return 5;}
        int len=(int)nr;
        for(struct nlmsghdr *h=(struct nlmsghdr*)buf;NLMSG_OK(h,len);h=NLMSG_NEXT(h,len)){
            if(h->nlmsg_seq!=1)continue;
            if(h->nlmsg_type==NLMSG_DONE){close(fd);return found?0:1;}
            if(h->nlmsg_type==NLMSG_ERROR){
                struct nlmsgerr *e=NLMSG_DATA(h);
                if(e->error){fprintf(stderr,"RTM_GETTFILTER %s %s: %s\n",argv[1],argv[2],strerror(-e->error));return 1;}
                continue;
            }
            if(h->nlmsg_type!=RTM_NEWTFILTER)continue;
            struct tcmsg *t=NLMSG_DATA(h);if(t->tcm_ifindex!=(int)idx)continue;
            int alen=(int)h->nlmsg_len-NLMSG_LENGTH(sizeof *t);
            for(struct rtattr *a=TCA_RTA(t);RTA_OK(a,alen);a=RTA_NEXT(a,alen)){
                if(a->rta_type==TCA_KIND && RTA_PAYLOAD(a)>=4 && !memcmp(RTA_DATA(a),"bpf",4)){
                    found=1;printf("BPF_CLASSIFIER %s %s ifindex=%u parent=%08x handle=%08x\n",argv[1],argv[2],idx,t->tcm_parent,t->tcm_handle);
                }
            }
        }
    }
}
