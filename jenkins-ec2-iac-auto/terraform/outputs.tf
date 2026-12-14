output "instance_id" { value = aws_instance.jenkins.id }
output "public_ip" { value = aws_eip.jenkins.public_ip }
output "private_ip" { value = aws_instance.jenkins.private_ip }
output "vpc_id" { value = aws_vpc.lab.id }
output "subnet_id" { value = aws_subnet.public.id }
output "security_group_id" { value = aws_security_group.jenkins.id }
output "key_name" { value = aws_key_pair.jenkins.key_name }
output "detected_client_ip" { value = local.detected_ipv4 }
output "private_key_path" { value = trimsuffix(pathexpand(var.public_key_path), ".pub") }
output "jenkins_url" {
  value       = "http://localhost:8080"
  description = "Use SSH tunnel; do not expose Jenkins 8080 publicly."
}
output "ssm_start_session" { value = "aws ssm start-session --target ${aws_instance.jenkins.id} --region ${var.aws_region}" }
output "prod_instance_id" { value = aws_instance.prod.id }
output "prod_public_ip" { value = aws_eip.prod.public_ip }
output "prod_private_ip" { value = aws_instance.prod.private_ip }
output "jenkins_ui_tunnel" {
  value       = "aws ssm start-session --target ${aws_instance.jenkins.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=8080,localPortNumber=8080"
  description = "Opens http://localhost:8080 to the Jenkins UI through Session Manager."
}
