#!/bin/bash
                
#SBATCH --ntasks-per-node=48
#SBATCH --nodes=8
#SBATCH --mem=120000
#SBATCH --licenses=fluent:1,hpcpack:3
#SBATCH --time=96:00:00
#SBATCH --partition=long
#SBATCH --mail-user=osama.zahid@tai.com.tr
#SBATCH --mail-type=ALL

total_core_num=$(($SLURM_JOB_NUM_NODES*$SLURM_NTASKS_PER_NODE))

## fixed
HOSTSFILE=.hostlist-job$SLURM_JOB_ID

if [ "$SLURM_PROCID" == "0" ]; then
    srun -n $total_core_num hostname -f | sort > $HOSTSFILE

    time /depo/mgmt/progs/ansys/v222/fluent/bin/fluent 3ddp -t $total_core_num -ssh -mpi=hpcx -cnf=$HOSTSFILE -pib -g -i run_study.jou

    rm -f $HOSTSFILE
fi

exit 0
