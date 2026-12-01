output "api_url" {
  value = "${aws_api_gateway_stage.v1.invoke_url}/tip"
}

output "api_key" {
  value     = aws_api_gateway_api_key.tablets.value
  sensitive = true
}

output "api_name" {
  value = aws_api_gateway_rest_api.this.name
}

output "endpoint_name" {
  value = aws_sagemaker_endpoint.this.name
}

output "model_version" {
  value = local.model_version
}

output "data_capture_enabled" {
  value = local.data_capture
}

output "drift_pipeline" {
  value = one(aws_sagemaker_pipeline.drift[*].pipeline_name)
}

output "autoscaling" {
  value = local.serverless ? null : {
    resource_id = aws_appautoscaling_target.endpoint[0].resource_id
    min         = aws_appautoscaling_target.endpoint[0].min_capacity
    max         = aws_appautoscaling_target.endpoint[0].max_capacity
  }
}
