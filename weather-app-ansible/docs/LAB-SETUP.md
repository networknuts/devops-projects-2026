# RHEL lab setup

## Inspected infrastructure

The authorized Proxmox host is `root@192.168.159.6`, node `px101-144`, running Proxmox VE 8.4.0. It contained template **9010 (`rhel10-template`)**, and `local:iso/rhel-10.2-x86_64-dvd.iso`. The project uses **full clones of 9010**, leaving that template and existing workloads intact. The guests report **Red Hat Enterprise Linux 10.2 (Coughlan)**.

| VM ID | Name | Address | vCPU | RAM | Main disk |
| --- | --- | --- | --- | --- | --- |
| 120 | weather-control | 10.77.250.8/28 | 2 | 4 GiB | 24 GiB |
| 121 | weather-web | 10.77.250.9/28 | 2 | 2 GiB | 20 GiB |
| 122 | weather-db | 10.77.250.10/28 | 2 | 2 GiB | 20 GiB |
| 123 | weather-cache | 10.77.250.11/28 | 2 | 1 GiB | 20 GiB |

The template also includes two 1 GiB auxiliary disks; clones retain them. The private bridge is `labsvc`, gateway `10.77.250.1`, with DNS `1.1.1.1`. The existing repository host is `10.77.250.2`; its BaseOS/AppStream mirror is under `/custom/`.

The four project VMs have automatic startup enabled. Startup order is control (10), database (20), cache (30), then web (40). To reproduce this setting on Proxmox:

```bash
qm set 120 --onboot 1 --startup order=10
qm set 122 --onboot 1 --startup order=20
qm set 123 --onboot 1 --startup order=30
qm set 121 --onboot 1 --startup order=40
```

No DHCP lease was available on the external bridge during setup. The final topology uses **one private NIC per VM**, fixed addresses, and outbound NAT. No public inbound port or router-forwarding rule is created.

## Recreate the VMs

These are one-time Proxmox shell commands, **not part of `site.yml`**. Check that the VM IDs and addresses are unused before running them. Do not rerun clone commands against existing VMs.

Create a dedicated SSH key on the laptop (`ssh-keygen -t ed25519`), and copy only its public half to `/root/weather-lab.pub` on Proxmox. In the initial build the local private key is `.local/lab_ed25519`; never commit it.

For the control VM, on Proxmox:

```bash
qm clone 9010 120 --name weather-control --full 1 --storage local-lvm
qm set 120 --cores 2 --memory 4096 --ciuser student \
  --sshkeys /root/weather-lab.pub \
  --ipconfig0 ip=10.77.250.8/28,gw=10.77.250.1 --nameserver 1.1.1.1
qm resize 120 scsi0 24G
qm start 120
```

Repeat the same explicit commands for 121/122/123 with the names, addresses, RAM and disk sizes in the table. All use template 9010, two vCPUs and `local-lvm` storage. Cloud-init configures the `student` account and SSH key. Wait until SSH is ready.

The hypervisor already has IPv4 forwarding enabled. To persist the lab's narrowly scoped egress rule:

```bash
# Copy scripts/weather-lab-egress.service to Proxmox first.
install -m 0644 weather-lab-egress.service /etc/systemd/system/weather-lab-egress.service
systemctl daemon-reload
systemctl enable --now weather-lab-egress.service
```

The rule matches only source `10.77.250.8/30` (the four VM addresses) leaving through `vmbr0`. The VMs themselves use `/28` masks; `/30` here is only a compact NAT source matcher. The service does not replace any firewall chains or existing rules.

## OS prerequisites

The existing template has Python, cloud-init, QEMU guest agent, SSH, a passwordless-sudo `student` account, and the local repositories. SELinux is enforcing. The guest agent disallows `guest-exec`; management uses SSH instead.

The template's `networknuts.repo` originally disabled RPM signature checking. On **each new VM**, the setup imported the installed Red Hat key and enabled verification:

```bash
sudo rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-redhat-release
sudo sed -i 's/gpgcheck=0/gpgcheck=1/' /etc/yum.repos.d/networknuts.repo
```

For another environment, configure your own authorized RHEL BaseOS/AppStream repositories instead. Do not assume the lab mirror is reachable externally.

## Control node access

From the project directory on the laptop:

```bash
ssh -J root@192.168.159.6 -i .local/lab_ed25519 student@10.77.250.8
```

Copy this project to `/home/student/ansible-weather`. Install the dedicated private key on the control node as `/home/student/.ssh/weather_lab`, mode `0600`; this allows it to manage only the VMs where the corresponding public key was installed. Keep `~/.ssh` mode `0700`.

Verify the three managed-host fingerprints and put their public host keys in the control node's `~/.ssh/known_hosts`. SSH host-key checking stays enabled. In the initial build these were the same keys already accepted when accessing the new VMs from the laptop through Proxmox.

Run `scripts/bootstrap-control.sh` as described in the README. The control-node tools are installed in `~/.venvs/ansible`; activate that virtual environment before using Navigator. Python on the managed hosts remains the RHEL system Python.

## Removal

Shut down only VM IDs 120–123 when the lab is no longer needed. Back up the project, Vault password, database, and cache before destroying VMs. Stop/disable `weather-lab-egress.service` to remove its single NAT rule. Do not delete template 9010, the package mirror, other VMs, or unrelated firewall rules.
